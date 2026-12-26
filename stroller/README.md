# Footstep-lock stroller

A baby stroller that locks its own rear wheels when somebody walks up to it. A LiDAR under the seat watches the ground around the parked stroller, and a small motor lets a steel pin into a slotted disc on each rear wheel. There is no camera, and only the parent carries anything, a phone or fob that releases the lock.

**It is a design and a simulation. Nothing has been built, no real sensor has been tried, and it is not ready for a child.**

| Folder | What is in it |
|---|---|
| `firmware/core` | Footstep detection, lock rules, LiDAR and wheel-sensor drivers, in portable C99 |
| `firmware/port_qemu` | The same code on an emulated Cortex-M4 |
| `sim` | Walking people, the LiDAR, 17 situations and the scoring |
| `tests` | The rules that must always hold |
| `video` | The film: story, rendering, titles and sound |
| `docs/design.md` | How it works, why it is built this way, results and limits |

The mechanical design is a separate 3D Builds page with the parts list and assembly steps. It isn't in this repository.

## Results in simulation

Each situation was played 300 times with random people, paths, speeds and clutter that the firmware had not been tuned on.

| Situation | Should | Did | Pins let go at (median) |
|---|---|---|---|
| Somebody walks up | Lock | 100% | 1.70 m |
| ...slowly | Lock | 100% | 1.23 m |
| ...running | Lock | 97.7% | 2.55 m |
| A child walks up | Lock | 100% | 1.28 m |
| Somebody in a long skirt walks up | Lock | 100% | 1.06 m |
| Somebody stands about, then comes | Lock | 99.0% | 1.16 m |
| One of a passing crowd comes over | Lock | 99.3% | 1.64 m |
| Somebody walks past | Stay free | 100% |  |
| ...runs past | Stay free | 99.7% |  |
| A crowd walks past | Stay free | 99.7% |  |
| Somebody stands about nearby | Stay free | 97.3% |  |
| The parent steps away | Stay free | 100% |  |
| Nobody there | Stay free | 100% |  |

"Did" for an approach means that the pins were let go before the person was within half a metre. The full table, with ranges and the situations that have no right answer, is in [docs/design.md](docs/design.md#results).

## Run it

You need Python 3.10 or later with `numpy` and `pytest`, and `gcc`. The Cortex-M4 test also needs `gcc-arm-none-eabi`, `libnewlib-arm-none-eabi` and `qemu-system-arm`, and is skipped without them.

```bash
cd stroller
python -m pytest tests                              # about half a minute
python sim/evaluate.py --runs 50                    # every situation, 50 times
python sim/evaluate.py --runs 300 --seed0 200000    # the table above
make -C firmware size qemu                          # memory use, and a replay on the emulated chip
```

`evaluate.py --set steps_walk=3` tries another setting from `fg_config`.

The film also needs `bpy`, `pillow`, `skia-python`, `ffmpeg`, the Inter font, and the CAD export from the 3D Builds page:

```bash
cd stroller/video
python story.py story.json
python render.py story.json stroller.json frames --plates --size 1280x720
python render.py story.json stroller.json frames --size 1280x720
python compose.py story.json frames ../sim/results.json film.mp4
```
