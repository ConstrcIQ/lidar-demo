# Danish winter stroller with a footstep lock

A stroller for Danish winters: deep hood, quilted footmuff, sheepskin liner, wide winter tyres. It locks its own rear wheels when somebody walks up to it. A LiDAR under the seat watches the ground around the parked stroller, and a small motor lets a steel pin into a slotted disc on each rear wheel. There is no camera, and only the parent carries anything, a phone or fob that releases the lock.

**It is a design and a simulation. Nothing has been built, no real sensor has been tried, and it is not ready for a child.**

| Folder | What is in it |
|---|---|
| `firmware/core` | Footstep detection, lock rules, LiDAR and wheel-sensor drivers, in portable C99 |
| `firmware/port_qemu` | The same code on an emulated Cortex-M4 |
| `sim` | Walking people, the LiDAR, falling snow, 17 situations and the scoring |
| `tests` | The rules that must always hold |
| `video` | The film: story, rendering, titles and sound |
| `docs/design.md` | How it works, why it is built this way, results and limits |

The mechanical design is a separate 3D Builds page with the parts list and assembly steps. It isn't in this repository.

## Results in simulation

Each situation was played 300 times in winter weather and 300 times dry, with random people, paths, speeds and clutter that the firmware had not been tuned on. Winter means snow from none to heavy, slush on the sensor window, boots and snow trousers, short slippery steps, and heaps of cleared snow.

| Situation | Should | In snow | Dry |
|---|---|---|---|
| Somebody walks up | Lock | 99.3% | 100% |
| ...slowly | Lock | 100% | 100% |
| ...running | Lock | 94.7% | 99.0% |
| A child walks up | Lock | 99.7% | 100% |
| Somebody in a long skirt walks up | Lock | 100% | 100% |
| Somebody stands about, then comes | Lock | 99.0% | 100% |
| One of a passing crowd comes over | Lock | 99.0% | 99.3% |
| Somebody walks past | Stay free | 100% | 100% |
| ...runs past | Stay free | 98.7% | 100% |
| A crowd walks past | Stay free | 99.0% | 100% |
| Somebody stands about nearby | Stay free | 95.0% | 96.3% |
| The parent steps away | Stay free | 100% | 100% |
| Nobody there | Stay free | 100% | 100% |

In snow it caught **98.8%** of all approaches in time and locked needlessly in **1.2%** of the rest. Dry, that was 99.8% and 0.6%.

For an approach, right means that the pins were let go before the person was within half a metre. The full table, with ranges and the situations that have no right answer, is in [docs/design.md](docs/design.md#results).

## Run it

You need Python 3.10 or later with `numpy` and `pytest`, and `gcc`. The Cortex-M4 test also needs `gcc-arm-none-eabi`, `libnewlib-arm-none-eabi` and `qemu-system-arm`, and is skipped without them.

```bash
cd stroller
python -m pytest tests                              # about a minute
python sim/evaluate.py --runs 50 --winter           # every situation, 50 times, in snow
python sim/evaluate.py --runs 300 --seed0 300000 --winter   # the snow column above
python sim/evaluate.py --runs 300 --seed0 400000    # the dry column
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
