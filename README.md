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

The current build uses **SPI mode 1 at 100 kHz**, **protocol version 20**, and **152-byte snapshots** on `/dev/spidev0.0`. The packet starts with `a5 14`. Build the firmware and run the Pi code from the same revision.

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

1. **Build the firmware.** Import the repository as an existing project in Code Composer Studio with **Copy projects into workspace** unchecked. The checked-in setup uses CCS 12.8.1, TI ARM Compiler 20.2.7.LTS, and TivaWare 2.2.0.295. If TivaWare is installed elsewhere, update the include and library paths in Debug and Release. Build and flash the LaunchPad through its onboard ICDI interface. The default firmware reads the physical controller.
2. **Prepare the Pi.** Use a checkout of the same revision with Python 3, Pygame, and `spidev`. Enable SPI in Raspberry Pi OS and confirm that `/dev/spidev0.0` exists. For the CRT setup, use a compatible 3.5 mm composite A/V cable from the Pi to the RF modulator and set the TV and modulator to the same channel.
3. **Start the game.** From the repository root, run the following in the Pi’s display session.

   ```sh
   python3 -m pi.main --controller
   ```

For bench testing over SSH, build the firmware with `DEVELOPMENT_SPI_KEYBOARD_INPUT=1` and run the Pi program without `--controller` from an interactive terminal with access to the Pi display. Use arrows to move, Z for A, X for B, and Enter for Start. Press Q, Escape, or Ctrl+C to exit.

If startup reports an SPI packet error, check that the Tiva is running and that both devices use the same protocol version and packet length. To check what the Pi expects:

```sh
python3 -B -c 'from pi.game_protocol import PROTOCOL_VERSION, PACKET_STRUCT; print(PROTOCOL_VERSION, PACKET_STRUCT.size)'
```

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
- `pi/` contains the SPI reader, renderer, audio playback, and assets.
- `tests/` contains host-side Python and C tests.

## License

Project code is available under the MIT License. Third-party artwork, audio, and trademarks belong to their respective owners.
