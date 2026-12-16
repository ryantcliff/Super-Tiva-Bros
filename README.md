# Super Tiva Bros

Super Tiva Bros is a side-scrolling platformer built for the **Tiva Entertainment System (TES)**, a custom console with a wired controller and 3D-printed enclosures. A Texas Instruments Tiva C LaunchPad runs the game, and a Raspberry Pi 2 renders the picture and plays audio on an RCA CRT television.

Built by **Ryan Antcliff** and **Jesse Maldonado Ramos** for **CSE 479**.

<img src="docs/images/tes-console-and-controller.jpg" alt="Assembled Tiva Entertainment System console and wired controller in gray and black 3D-printed enclosures" width="680">

## Play World 1-1

Guide Tivo through the surface course and an underground bonus area. Collect LEDs, use pipes, stomp enemies, and hit reward blocks from below. At the goal, the Guatemalan flag descends as Tivo slides down the pole, then he walks to the castle door. Higher grabs earn more points.

| Control | Action |
| --- | --- |
| D-pad left / right | Move |
| A | Jump or confirm a menu choice |
| B | Fire when a flower power-up is active |
| D-pad at a linked pipe | Press toward its opening to enter |
| Start | Pause, resume, or open the option to restart |

The HUD tracks LEDs, score, and lives. World 1-1 is the project showcase. The repository also includes in-progress layouts for Worlds 1-2 and 1-3.

| Pickup | Effect |
| --- | --- |
| LED | Adds to the LED counter and score |
| Battery | Makes Tivo bigger and lets him jump slightly higher |
| One Flower | Fires a bouncing shot that damages vulnerable enemies |
| Zero Flower | Fires a shot that slides along the ground and temporarily freezes vulnerable enemies |
| Static Shield | Grants an extra life. Its hidden block becomes solid when revealed. |
| RGB LED | Gives Tivo 12 seconds of super mode. He runs faster, jumps higher, defeats enemies on contact, and is immune to enemy attacks while a separate music track plays. |

## How the console works

| Component | Job |
| --- | --- |
| **TES-CTRL-MK2 controller** | A wired eight-button controller with a custom PCB and 3D-printed enclosure. The Tiva reads active-low button inputs through a 74HC165 parallel-in, serial-out shift register. |
| **TI EK-TM4C1294XL LaunchPad** | The TM4C1294NCPDT Cortex-M4F runs gameplay at a fixed 60 Hz. It owns physics, collisions, enemy behavior, projectiles, level progression, and scoring. |
| **Raspberry Pi 2 Model B** | Polls the Tiva, renders the 256 × 224 scene in Pygame, and plays music and sound effects. |
| **RCA XL-100 CRT** | Displays the Pi’s composite output via an external RF modulator when using the television’s coaxial input. |

<img src="docs/images/tes-console-internals.jpg" alt="Open TES enclosure showing the Raspberry Pi, red Tiva C LaunchPad, and inter-board wiring" width="680">

The Pi is the SPI controller and the Tiva’s interrupt-driven SSI2 peripheral returns a compact binary snapshot. The Pi draws the frame locally using the reported camera, player, enemies, pickups, projectiles, HUD, and event counters. It signals back when the level-finish audio has completed so the Tiva can advance. The same link carries input in the optional SSH keyboard development mode.

The Pi uses **SPI mode 1 at 100 kHz** on `/dev/spidev0.0`. Build the firmware and run the Pi code from the same checkout so the protocol version, packet length, and level data agree.

| Raspberry Pi GPIO header | Tiva |
| --- | --- |
| Pin 23 / GPIO11 / SCLK | PD3 / SSI2CLK |
| Pin 24 / GPIO8 / CE0 | PD2 / SSI2FSS |
| Pin 21 / GPIO9 / MISO | PD1 / SSI2TX |
| Pin 19 / GPIO10 / MOSI | PD0 / SSI2RX |
| Pin 6 or 25 / GND | GND |

The SPI bus uses 3.3 V logic and a shared ground. Power down before changing the wiring and keep the boards’ 5 V rails separate.

The console tray, lid, rear I/O panel, controller shells, and button caps are available as 3MF files.

## Build and run

The firmware workflow runs from the Raspberry Pi shell, including over SSH. It uses Arm GCC and OpenOCD with the LaunchPad’s onboard ICDI debugger.

1. **Install the tools** on Raspberry Pi OS:

   ```sh
   sudo apt update
   sudo apt install --no-install-recommends git python3 python3-pygame python3-spidev \
       gcc-arm-none-eabi binutils-arm-none-eabi libnewlib-arm-none-eabi openocd
   ```

2. **Connect the hardware.** Connect the LaunchPad’s **DEBUG USB** port to the Pi. Enable SPI in Raspberry Pi OS and confirm that `/dev/spidev0.0` exists. For the CRT setup, use a compatible 3.5 mm composite A/V cable from the Pi to the RF modulator and set the TV and modulator to the same channel.

3. **Build and test.** From the repository root, with the renderer stopped, run:

   ```sh
   ./tools/stb.py build
   ./tools/stb.py status
   ./tools/stb.py backup   # Save the existing firmware before the first flash
   ./tools/stb.py flash
   ./tools/stb.py probe
   ```

   The build uses `-O2`, checks the reset, SysTick, and SSI2 vectors, and saves the ELF and map under `$XDG_STATE_HOME/stb-gcc` (default `~/.local/state/stb-gcc`). Check that `status` reports the same firmware and Pi reader protocol before flashing. `flash` programs the latest successful build for this checkout, verifies the image, and confirms a software reset. It programs word by word to work around ICDI block-write timeouts, so output may pause for a minute or more. `probe` checks for 40 valid snapshots with advancing sequence numbers.

4. **Start the game.** From the same checkout, run this in the Pi’s display session:

   ```sh
   python3 -m pi.main --controller
   ```

For keyboard bench testing over SSH, use `./tools/stb.py build --keyboard` before flashing. Run the Pi program without `--controller` from an interactive terminal with access to the Pi display. Use arrows to move, Z for A, X for B, and Enter for Start. Press Q, Escape, or Ctrl+C to exit. Use a plain `build` to return to physical controller input.

Use `./tools/stb.py reset` to restart the Tiva over SSH, `./tools/stb.py restore /path/to/before-flash.bin` to restore a verified full flash backup, or `./tools/stb.py --help` for all commands. If OpenOCD reports an `SRST error` on connection, check the later flash verification and software-reset results.

## Level painter

Design Super Tiva Bros levels with the desktop painter. The [painter and setup guide](https://github.com/ryantcliff/Super-Tiva-Bros/tree/1-2#level-painter) are on the `1-2` branch with its matching level format. [Download the ZIP](https://github.com/ryantcliff/Super-Tiva-Bros/archive/refs/heads/1-2.zip) to get the editor and project assets without installing Git.

## Develop levels and audio

Maps are authored in JSON. The Pi reads them at runtime, while the generator produces the collision and gameplay tables compiled into the Tiva firmware. After changing maps or generator inputs, regenerate the tables and deploy matching copies to both boards.

```sh
python3 tools/generate_levels.py
python3 tools/generate_levels.py --check
python3 -m tools.preview_level 0
```

The Pygame preview runs without the Tiva. On Windows, use `python` if that is the installed launcher. Run the Python test suite from a Linux environment:

```sh
python3 -m unittest discover -s tests -p 'test_*.py' -v
```

- `src/` and `include/` contain the firmware and hardware interfaces.
- `firmware/` contains the GCC startup code and linker script for the TM4C1294.
- `pi/` contains the SPI reader, renderer, audio playback, and assets.
- `tests/` contains host-side Python and C tests.

## License

Project code is available under the MIT License. Third-party artwork, audio, and trademarks belong to their respective owners.
