#!/usr/bin/env python3
"""Build, flash, reset, and test Super Tiva Bros from a Raspberry Pi shell."""

import argparse
import datetime
import fcntl
import hashlib
import os
from pathlib import Path
import re
import shlex
import struct
import subprocess
import sys
import tempfile


STATE = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "stb-gcc"
GCC = "arm-none-eabi-gcc"
CPU = ("-mcpu=cortex-m4", "-mthumb")
BOARD = "board/ti_ek-tm4c1294xl.cfg"
TARGET = "tm4c1294ncpdt.cpu"
FLASH_SIZE = 1024 * 1024
STACK_TOP = 0x20040000
STARTUP = "tm4c1294ncpdt_startup_ccs.c"
ELF_NAME = "super-tiva-bros.elf"
TI_ASSEMBLY = {
    "src/controller_gpio_init.s": {"input_controller_gpio_init", "input_controller_delay"},
    "src/uart_init.s": {"uart_init"},
}

LINKER = """ENTRY(ResetISR)

MEMORY
{
    FLASH (rx)  : ORIGIN = 0x00000000, LENGTH = 1024K
    SRAM  (rwx) : ORIGIN = 0x20000000, LENGTH = 256K
}

__STACK_TOP = ORIGIN(SRAM) + LENGTH(SRAM);

SECTIONS
{
    .intvecs ORIGIN(FLASH) : { KEEP(*(.intvecs)) } > FLASH
    .text : { *(.text .text.*) *(.rodata .rodata.*) } > FLASH
    .ARM.extab : { *(.ARM.extab* .gnu.linkonce.armextab.*) } > FLASH
    .ARM.exidx :
    {
        __exidx_start = .;
        *(.ARM.exidx* .gnu.linkonce.armexidx.*)
        __exidx_end = .;
    } > FLASH

    .data :
    {
        . = ALIGN(4);
        __data_start__ = .;
        *(.data .data.*)
        . = ALIGN(4);
        __data_end__ = .;
    } > SRAM AT> FLASH
    __data_load__ = LOADADDR(.data);

    .bss (NOLOAD) :
    {
        . = ALIGN(4);
        __bss_start__ = .;
        *(.bss .bss.*) *(COMMON)
        . = ALIGN(4);
        __bss_end__ = .;
    } > SRAM

    PROVIDE(end = __bss_end__);
    PROVIDE(_end = __bss_end__);
}
"""

GCC_DECLARATIONS = """extern void main(void);
extern const uint32_t __data_load__[];
extern uint32_t __data_start__[];
extern uint32_t __data_end__[];
extern uint32_t __bss_start__[];
extern uint32_t __bss_end__[];"""

GCC_RESET = """{
    const uint32_t *source = __data_load__;
    for (uint32_t *dest = __data_start__; dest != __data_end__; ++dest) {
        *dest = *source++;
    }
    for (uint32_t *dest = __bss_start__; dest != __bss_end__; ++dest) {
        *dest = 0;
    }

    main();
    for (;;) {
    }
}"""

PROBE = """import sys
from collections import Counter
from time import sleep
from pi.game_protocol import PACKET_STRUCT, PROTOCOL_VERSION
from pi.tiva_game_state import TivaGameStateReader

speed, count = map(int, sys.argv[1:])
print(f"Protocol {PROTOCOL_VERSION}, {PACKET_STRUCT.size} bytes at {speed} Hz")
sequences = []
errors = Counter()
with TivaGameStateReader(max_speed_hz=speed) as reader:
    for _ in range(count):
        try:
            sequences.append(reader.poll().sequence)
        except ValueError as exc:
            errors[str(exc)] += 1
        sleep(0.05)
print(f"{len(sequences)}/{count} valid, {len(set(sequences))} distinct sequences")
if errors:
    print(f"Decode errors: {dict(errors)}")
if errors or len(set(sequences)) < 2:
    raise SystemExit("SPI check failed: expected valid snapshots with advancing sequence numbers.")
"""


def run(*args, cwd=None, capture=False):
    return subprocess.run(
        args, cwd=cwd, check=True, text=True,
        stdout=subprocess.PIPE if capture else None,
    ).stdout


def repository(directory):
    root = Path(run("git", "rev-parse", "--show-toplevel", cwd=directory, capture=True).strip())
    if not (root / STARTUP).is_file() or not (root / "include/protocol.h").is_file():
        raise ValueError(f"{root} does not look like a Super Tiva Bros firmware checkout.")
    return root


def epoch_label():
    return datetime.datetime.now().strftime("%Y%m%d-%H%M%S")


def replace_once(source, pattern, replacement):
    result, count = re.subn(pattern, lambda _match: replacement, source)
    if count != 1:
        raise ValueError(f"Expected one match in the CCS startup file for {pattern!r}; found {count}.")
    return result


def convert_startup(original, destination):
    source = original.read_text(encoding="utf-8")
    source = replace_once(source, r"extern void _c_int00\(void\);", GCC_DECLARATIONS)
    source = replace_once(
        source, r'#pragma\s+DATA_SECTION\s*\(\s*g_pfnVectors\s*,\s*"\.intvecs"\s*\)',
        '__attribute__((section(".intvecs"), used))',
    )
    source = replace_once(
        source, r"(?m)^ResetISR\(void\)\s*\{[^{}]*^\}", "ResetISR(void)\n" + GCC_RESET,
    )
    destination.write_text(source, encoding="utf-8")


def convert_assembly(original, destination, functions):
    lines = [".syntax unified", ".cpu cortex-m4", ".thumb"]
    for line in original.read_text(encoding="utf-8").splitlines():
        line = line.replace(";", "@", 1)
        if line.strip().removesuffix(":") in functions and line.strip().endswith(":"):
            lines.append("    .thumb_func")
        lines.append(line)
    destination.write_text("\n".join(lines) + "\n", encoding="utf-8")


def check_vectors(elf):
    sections = run("arm-none-eabi-objdump", "-h", "-j", ".intvecs", elf, capture=True)
    if not re.search(r"\s\.intvecs\s+00000208\s+00000000\s+00000000\s", sections):
        raise ValueError("Expected a 520-byte vector table at flash address 0x00000000.")
    symbols = {}
    for line in run("arm-none-eabi-nm", "-n", elf, capture=True).splitlines():
        fields = line.split()
        if len(fields) == 3 and fields[2] in {"ResetISR", "SysTick_Handler", "SSI2_Handler"}:
            symbols[fields[2]] = int(fields[0], 16)
    with tempfile.TemporaryDirectory() as scratch:
        binary = Path(scratch) / "vectors.bin"
        run("arm-none-eabi-objcopy", "-O", "binary", "-j", ".intvecs", elf, binary)
        vectors = binary.read_bytes()
    if struct.unpack_from("<I", vectors)[0] != STACK_TOP:
        raise ValueError("The flash vector table has an unexpected initial stack pointer.")
    for slot, name in ((1, "ResetISR"), (15, "SysTick_Handler"), (70, "SSI2_Handler")):
        address = struct.unpack_from("<I", vectors, slot * 4)[0]
        if name not in symbols or address != (symbols[name] | 1):
            raise ValueError(f"Vector {slot} does not point to the Thumb handler {name}.")
        print(f"Vector {slot:2}  {name:16}  0x{address:08x}  OK", flush=True)


def protocol_version(path):
    if not path.is_file():
        return None
    match = re.search(
        r"(?m)^\s*(?:#define\s+)?PROTOCOL_VERSION\s*=?\s*(0[xX][0-9A-Fa-f]+|[0-9]+)",
        path.read_text(encoding="utf-8"),
    )
    return int(match[1], 0) if match else None


def report_protocol(firmware, reader):
    print(f"Firmware protocol: {firmware}; Pi reader protocol: {reader}")
    if firmware is not None and reader is not None and firmware != reader:
        print("Protocol mismatch. Use a matching reader for the SPI probe.", file=sys.stderr)


def build(root, state, keyboard):
    output = Path(tempfile.mkdtemp(prefix=f"build-{epoch_label()}-", dir=state))
    generated = output / "generated"
    generated.mkdir()
    startup = generated / "startup_gcc.c"
    linker = generated / "tm4c1294.ld"
    convert_startup(root / STARTUP, startup)
    linker.write_text(LINKER, encoding="utf-8")
    paths = run(
        "git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", "src/",
        cwd=root, capture=True,
    ).split("\0")
    sources = sorted({name for name in paths if Path(name).suffix in {".c", ".s", ".S"}
                      and (root / name).is_file()})
    if "src/main.c" not in sources:
        raise ValueError("No firmware entry point found at src/main.c.")
    c_flags = ("-std=gnu99", "-O2", "-Iinclude")
    if keyboard:
        c_flags += ("-DDEVELOPMENT_SPI_KEYBOARD_INPUT=1",)
    objects = []
    for name in sources:
        source = root / name
        obj = output / (name + ".o")
        obj.parent.mkdir(parents=True, exist_ok=True)
        if name in TI_ASSEMBLY:
            source = generated / source.name
            convert_assembly(root / name, source, TI_ASSEMBLY[name])
        flags = c_flags if source.suffix == ".c" else ()
        print(f"Compiling {name}", flush=True)
        run(GCC, *CPU, "-g", *flags, "-c", source, "-o", obj, cwd=root)
        objects.append(obj)

    startup_obj = output / "startup_gcc.o"
    run(GCC, *CPU, "-std=gnu99", "-g", "-ffreestanding", "-c", startup,
        "-o", startup_obj, cwd=root)
    elf = output / ELF_NAME
    run(GCC, *CPU, "-nostartfiles", "--specs=nosys.specs", "-T", linker,
        "-Xlinker", "-Map=" + str(output / "super-tiva-bros.map"), "-o", elf,
        startup_obj, *objects, "-lm", cwd=root)
    run("arm-none-eabi-size", elf)
    check_vectors(elf)

    firmware = protocol_version(root / "include/protocol.h")
    (output / "protocol-version").write_text(f"{firmware if firmware is not None else ''}\n")
    input_mode = "SSH keyboard over SPI" if keyboard else "physical controller"
    (output / "input-mode").write_text(input_mode + "\n")
    pending = state / f".latest-{output.name}"
    pending.symlink_to(output.name, target_is_directory=True)
    pending.replace(state / "latest")
    report_protocol(firmware, protocol_version(root / "pi/game_protocol.py"))
    print(f"Input: {input_mode}")
    print(f"ELF: {elf}")


def tcl_path(path):
    escaped = re.sub(r'([\\\"$\[\]])', r'\\\1', str(path.resolve()))
    return '"' + escaped + '"'


def openocd(*commands, slow=False, capture=False):
    args = ["openocd", "-f", BOARD, "-c", "bindto 127.0.0.1"]
    if slow:
        args += ["-c", f"{TARGET} configure -work-area-size 0"]
    for command in ("init", "halt 2000", *commands, "shutdown"):
        args += ["-c", command]
    if not capture:
        run(*args)
        return ""
    lines = []
    with subprocess.Popen(args, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as process:
        for line in process.stdout:
            print(line, end="", flush=True)
            lines.append(line)
        status = process.wait()
    if status:
        raise subprocess.CalledProcessError(status, args)
    return "".join(lines)


def reset():
    output = openocd(
        'set cause [lindex [read_memory 0x400FE05C 32 1] 0]; '
        'mww 0x400FE05C [expr {$cause & ~0x10}]',
        'if {[lindex [read_memory 0x400FE05C 32 1] 0] & 0x10} {error "Could not clear the software reset flag"}',
        'if {[catch {mww 0xE000ED0C 0x05FA0004} msg]} {echo "Reset write reported: $msg"}',
        "sleep 300",
        "halt 2000",
        'if {!([lindex [read_memory 0x400FE05C 32 1] 0] & 0x10)} {error "Software reset was not observed"}',
        "resume",
        'echo "Software reset confirmed"',
        capture=True,
    )
    if "Software reset confirmed" not in output:
        raise ValueError("OpenOCD did not confirm a software reset.")


def backup(directory):
    destination = directory / "before-flash.bin"
    first = directory / "first-read.bin"
    second = directory / "second-read.bin"
    openocd(
        f"dump_image {tcl_path(first)} 0x00000000 0x00100000",
        f"dump_image {tcl_path(second)} 0x00000000 0x00100000",
        "resume",
    )
    data = first.read_bytes()
    if len(data) != FLASH_SIZE or data != second.read_bytes():
        raise ValueError(f"Flash backup readback did not match. See {directory}.")
    first.replace(destination)
    second.unlink()
    digest = hashlib.sha256(data).hexdigest()
    (directory / "SHA256SUMS").write_text(f"{digest}  {destination.name}\n")
    print(f"Verified backup: {destination}\nSHA-256: {digest}")


def program(path, raw=False):
    suffix = " 0x00000000 bin" if raw else ""
    image = tcl_path(path) + suffix
    print("Programming flash word by word. Output may pause for a few minutes.", flush=True)
    result = openocd(
        f"flash write_image erase {image}",
        f"verify_image {image}",
        slow=True, capture=True,
    )
    if not re.search(r"\bverified\s+[1-9][0-9]*\s+bytes\b", result):
        raise ValueError("OpenOCD did not report a verified image. The target was left halted.")


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd(), help="Super Tiva Bros checkout")
    commands = parser.add_subparsers(dest="command", required=True)
    build_cmd = commands.add_parser("build", help="build and check the -O2 GCC firmware without touching hardware")
    build_cmd.add_argument("--keyboard", action="store_true", help="use SSH keyboard input over SPI")
    commands.add_parser("status", help="show the latest successful build and protocol versions")
    commands.add_parser("backup", help="read and compare two full flash dumps")
    commands.add_parser("reset", help="request and confirm a software reset over SSH")

    flash = commands.add_parser("flash", help="write, verify, and restart the latest successful ELF")
    flash.add_argument("--elf", type=Path, help="use this ELF instead of the latest successful build")
    flash.add_argument("--no-reset", action="store_true", help="leave the target halted after verification")

    restore = commands.add_parser("restore", help="write and verify a 1 MiB flash backup at address zero")
    restore.add_argument("image", type=Path)
    restore.add_argument("--no-reset", action="store_true", help="leave the target halted after verification")

    probe = commands.add_parser("probe", help="check live SPI snapshots with a Pi reader")
    probe.add_argument("--reader-root", type=Path, help="use the reader from a matching checkout or archive")
    probe.add_argument("--speed", type=int, default=100000, help="SPI clock in Hz")
    probe.add_argument("--count", type=int, default=40, help="number of snapshots")
    return parser.parse_args()


def main():
    args = parse_args()
    root = repository(args.repo)
    key = hashlib.sha256(os.fsencode(root)).hexdigest()[:12]
    state = STATE / f"{root.name}-{key}"
    state.mkdir(parents=True, exist_ok=True)
    latest = state / "latest"
    if args.command == "build":
        build(root, state, args.keyboard)
        return
    if args.command == "status":
        print(f"Checkout: {root}")
        artifact = latest / ELF_NAME
        if artifact.is_file():
            print(f"Latest ELF: {artifact.resolve()}")
            saved = (latest / "protocol-version").read_text().strip()
            report_protocol(int(saved) if saved else None,
                            protocol_version(root / "pi/game_protocol.py"))
            input_mode = latest / "input-mode"
            if input_mode.is_file():
                print(f"Input: {input_mode.read_text().strip()}")
        else:
            print("Run stb build to create the first ELF.")
        return

    with (STATE / "hardware.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.command == "backup":
            backup(Path(tempfile.mkdtemp(prefix=f"backup-{epoch_label()}-", dir=state)))
        elif args.command == "reset":
            reset()
        elif args.command == "flash":
            elf = (args.elf or latest / ELF_NAME).expanduser().resolve(strict=True)
            check_vectors(elf)
            program(elf)
            if not args.no_reset:
                reset()
        elif args.command == "restore":
            image = args.image.expanduser().resolve(strict=True)
            if image.stat().st_size != FLASH_SIZE:
                raise ValueError("Expected a full 1 MiB raw flash backup.")
            stack, handler = struct.unpack_from("<II", image.read_bytes())
            if not (0x20000000 < stack <= STACK_TOP and 1 < handler < FLASH_SIZE and handler & 1):
                raise ValueError("The backup does not have plausible Tiva reset vectors.")
            program(image, raw=True)
            if not args.no_reset:
                reset()
        elif args.command == "probe":
            if args.speed <= 0 or args.count < 2:
                raise ValueError("Set a positive SPI speed and a count of at least two.")
            reader = (args.reader_root or root).expanduser().resolve()
            if not (reader / "pi/tiva_game_state.py").is_file():
                raise ValueError(f"No Pi SPI reader found under {reader}.")
            run(sys.executable, "-B", "-c", PROBE, str(args.speed), str(args.count), cwd=reader)


if __name__ == "__main__":
    try:
        main()
    except BlockingIOError:
        sys.exit("Another stb command is already using the hardware.")
    except subprocess.CalledProcessError as error:
        if error.stderr:
            print(error.stderr, file=sys.stderr, end="")
        sys.exit(f"Command failed ({error.returncode}): {shlex.join(map(os.fspath, error.cmd))}")
    except (OSError, ValueError) as error:
        sys.exit(str(error))
    except KeyboardInterrupt:
        sys.exit(130)
