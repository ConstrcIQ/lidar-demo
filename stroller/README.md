# Danish winter pram with a footstep lock

A classic Danish *barnevogn* for winter: a deep body hung in leather straps from two long steel springs, a big round hood, a quilted apron and large spoked wheels. It locks its own rear wheels when somebody walks up to it, and brakes by itself if the parent lets go. A LiDAR under the body watches the ground around it, and one small motor lets one spring put on the drum brakes in both rear hubs. There is no camera, and only the parent carries anything, a fob that releases the brakes.

**It is a design and a simulation. Nothing has been built, no real sensor has been tried, and it is not ready for a child.**

| Folder | What is in it |
|---|---|
| `firmware/core` | Footstep detection, lock rules, LiDAR and wheel-sensor drivers, in portable C99 |
| `firmware/port_qemu` | The same code on an emulated Cortex-M4 |
| `sim` | Walking people, the LiDAR, falling snow, 17 situations and the scoring |
| `tests` | The rules that must always hold |
| `video` | The film (`film.mp4`) and how it is made: story, rendering, titles and sound |
| `docs/design.md` | How it works, results and limits |
| `docs/decisions.md` | Every solution compared with its alternatives |

The mechanical design is a separate 3D Builds page with the parts list and assembly steps. It isn't in this repository. It has 122 parts, down from 312 in the version before.

## Results in simulation

Each situation was played 300 times in winter weather and 300 times dry, with random people, paths, speeds and clutter that the firmware had not been tuned on. Winter means snow from none to heavy, slush on the sensor window, boots and snow trousers, short slippery steps, and heaps of cleared snow.

| Situation | Should | In snow | Dry |
|---|---|---|---|
| Somebody walks up | Lock | 99.3% | 100% |
| ...slowly | Lock | 100% | 100% |
| ...running | Lock | 97.0% | 99.3% |
| A child walks up | Lock | 99.0% | 100% |
| Somebody in a long skirt walks up | Lock | 99.7% | 100% |
| Somebody stands about, then comes | Lock | 99.7% | 100% |
| One of a passing crowd comes over | Lock | 99.3% | 98.0% |
| Somebody walks past | Stay free | 99.7% | 100% |
| ...runs past | Stay free | 100% | 99.7% |
| A crowd walks past | Stay free | 97.3% | 99.7% |
| Somebody stands about nearby | Stay free | 98.3% | 98.0% |
| The parent steps away | Stay free | 100% | 100% |
| Nobody there | Stay free | 100% | 99.7% |

In snow it caught **99.1%** of all approaches in time and locked needlessly in **0.8%** of the rest. Dry, that was 99.6% and 0.5%.

For an approach, right means that the brakes were on before the person was within half a metre. The full table, with ranges and the situations that have no right answer, is in [docs/design.md](docs/design.md#results).

## Run it

You need Python 3.10 or later with `numpy` and `pytest`, and `gcc`. The Cortex-M4 test also needs `gcc-arm-none-eabi`, `libnewlib-arm-none-eabi` and `qemu-system-arm`, and is skipped without them.

```bash
cd stroller
python -m pytest tests                              # about a minute
python sim/evaluate.py --runs 50 --winter           # every situation, 50 times, in snow
python sim/evaluate.py --runs 300 --seed0 500000 --winter   # the snow column above
python sim/evaluate.py --runs 300 --seed0 600000    # the dry column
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
