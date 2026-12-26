# How the winter stroller and its footstep lock work

1. [What it does](#what-it-does)
2. [Made for winter](#made-for-winter)
3. [Where to mount the LiDAR](#where-to-mount-the-lidar)
4. [Finding footsteps](#finding-footsteps)
5. [When it locks and lets go](#when-it-locks-and-lets-go)
6. [The lock](#the-lock)
7. [Results](#results)
8. [Limits](#limits)
9. [What to do next](#what-to-do-next)

## What it does

The parent parks the stroller and lets go of the handle. From then on a 2D LiDAR under the seat measures the distance to everything around it, 500 points per turn and 10 turns a second, in one flat plane at shin height. The firmware picks out people by their legs, finds each footstep, and works out whether the person is on the way to the stroller. If so, it lets a pin into each rear wheel. To take the pins out again, the parent holds the handle and presses the lock button for half a second, with their paired phone or fob nearby.

The same button locks the wheels by hand. **Press it before you let go**, above all on a slope. The automatic lock is there for the times when nobody did.

It stops the stroller from being wheeled away. It doesn't stop anyone from lifting it or taking the child out.

## Made for winter

| Winter does this | So the stroller has |
|---|---|
| Cold and wind | A deep hood with a visor, a quilted footmuff to chest height, a sheepskin liner. The hood opening is never covered |
| Dark by four in the afternoon | Reflective piping on the hood, and a light ring on the handle |
| Snow and slush under the wheels | Wide tyres with deep tread on solid foam, so they can't go flat |
| Slush thrown at the sensor and the lock | Mud flaps behind the front wheels, a brow over the LiDAR window, seals round the pins, drain holes |
| Mittens | Pressure strips on the front and back of the handle instead of a touch sensor, and a lock button big enough for a mittened thumb |
| Falling snow in front of the LiDAR | A snow filter, see [Finding footsteps](#finding-footsteps) |
| Snow on the LiDAR window | The firmware notices, because it can no longer see its own frame. Parked, it locks |
| A cold battery | An insulated pouch, and a charger that is meant to refuse below 5 °C, because charging a frozen lithium battery can damage it and start a fire |

**Locked wheels still slide on ice.** See the table under [When it locks and lets go](#when-it-locks-and-lets-go).

## Where to mount the LiDAR

The scanner is an LDROBOT STL-19P. Its [datasheet](https://files.waveshare.com/wiki/D500-LiDAR-Kit/LDROBOT_STL-19P_Datasheet_EN_v1.0(1).pdf) gives 5,000 points a second at 10 Hz, and a range from 0.03 m to 12 m on white targets and 8 m on black ones.

It hangs in the middle, under the deck, with its plane **270 mm** above the ground. That is just above the wheels, which are 250 mm at the rear and 180 mm at the front. Lower down, the wheels block the view. Out of 240 simulated approaches at each height, this many were caught too late:

| Height | Too late |
|---|---|
| 160 mm | 16.7% |
| 200 mm | 8.3% |
| 270 mm | 1.2% |

Above the wheels, only the four frame legs are in the way. Round 25 mm tubes there cast shadows wide enough to hide a leg, so in the scan plane the frame is flat blades about 14 mm wide, edge-on to the scanner. When somebody walked straight up the shadow of a frame leg, this many were caught too late:

| Frame leg | Too late |
|---|---|
| Round, 25 mm | 26.9% |
| Flat, 16 mm | 2.5% |
| Flat, 12 mm | 1.2% |

Both studies used an early version of the firmware, so compare the rows with each other and not with the final results.

## Finding footsteps

The code is `fg_scan` in `firmware/core/footguard.c`.

1. **Remove what doesn't move.** Each direction has two remembered distances. An echo that stays put becomes background, such as a wall, a bench or a tree. Somebody who stops close by is kept as a person.
2. **Ignore snow.** A snowflake gives an echo in one beam, seldom two, while a leg fills several. The firmware counts such lone echoes. When there are many it treats it as snowing, drops the lone ones close by, and only starts to follow something that is at least three beams wide, or two beyond 2.5 m, where a leg is no wider than that itself.
3. **Group and follow.** Neighbouring echoes form a leg or a pair of legs. A Kalman filter follows each person's position and speed.
4. **Find the steps.** A footstep is a foot that stands still while its owner keeps moving: the body has gone on by at least 15 cm while the foot moved less than 6.5 cm. A ball or a trolley doesn't do that.
5. **Judge.** It locks on footsteps when the person has taken two steps closer (one if running), their path passes within 45 cm of the stroller, and they would arrive within 1.4 s or are already within 80 cm. Their direction must also be known well enough, and they must have been seen in most recent scans, so that dust or a stray echo doesn't lock it.

Before the snow filter, the parked stroller locked with nobody there in 36 of 60 simulated winter runs. With it, that happened in none of 300 new ones.

There are two backstops that need no footsteps. Anything that would hit the stroller within 0.9 s locks it, and so does anything that stays within 35 cm once the parent has stepped away. A long skirt that hides the feet is mostly caught by the first one.

## When it locks and lets go

The code is `fg_tick`. These rules come before anything the LiDAR says, and each has a test.

- **While the parent pushes it, only the button locks it.** Losing the key signal, the LiDAR or the battery changes nothing but the light.
- **It never lets go by itself.** On a slope, that would send it rolling.
- **Letting go takes a hand, a key and a press.** A touch on the grip isn't enough, even with the parent's phone nearby, because that could be a brother or sister while the parent sits next to them. If the phone is dead, holding grip and button for ten seconds also works, with the buzzer sounding from the first second on.
- **It also locks** if somebody without the key grips the handle, if it rolls with no hand on it, if the LiDAR goes silent or its window is covered, if the battery is low, or from the app.
- **It doesn't trust the grip for ever.** A wet or broken grip sensor could feel a hand that isn't there. So it locks after standing still for a minute with a hand on it, or 15 seconds if the phone or fob is gone too. After locking itself like that, it takes a 1.5 second press to release, so that a press meant to lock it doesn't set it free.
- **It doesn't grab a stroller that is moving fast.** Above 0.4 m/s it sounds the buzzer, and locks once it is slow enough. If it is gathering speed with no hand on it, the limit is 1 m/s, because a hard stop is then better than a runaway. A stop that sudden while rolling backwards could tip it, and that needs testing.
- **It warns before it stops somebody who is pushing.** If the grip doesn't feel the hand and the speed is steady, it buzzes for 1.5 seconds first.
- **It doesn't take silent wheel sensors for standing still.** If the LiDAR sees the street go by for five seconds while both wheel sensors are quiet, it shows red, buzzes, and locks only once it is standing still with no hand on it. This needs something to see on the street, so it doesn't work between two bare walls.
- **A power cut changes nothing.** If the pins are in when the power comes back, it stays locked. If they are out, it first checks for half a second whether somebody is pushing. The motors don't move in that time.
- **The light tells what it is doing.** Teal: watching. Blinking amber: locked, but no pin has found a slot yet, so rock it until the light is steady. Steady amber: a pin is in. White: free to push. Red: brush the window, charge soon, and park with the knobs. Red with the buzzer: a fault. No light: the battery is flat and the button is dead, so park with the knobs.

`tests/test_wheels.py` lets go of the handle on a slope, with the wheel sensor's coarse pulses and pins that need a slot. This is the longest it rolled before it stopped, out of 40 times each:

| Let go from standing | Dry | Wet | Packed snow | Ice |
|---|---|---|---|---|
| 3% slope | 0.09 m | 0.09 m | 0.10 m | 0.15 m |
| 5% | 0.14 m | 0.15 m | 0.21 m | **slides** |
| 8% | 0.20 m | 0.23 m | 0.65 m | **slides** |
| 10% | 0.23 m | 0.28 m | **slides** | **slides** |
| 15% | 0.36 m | 0.62 m | **slides** | **slides** |

| Button pressed first | Dry | Wet | Packed snow | Ice |
|---|---|---|---|---|
| 3% slope | 0.03 m | 0.03 m | 0.03 m | 0.05 m |
| 5% | 0.03 m | 0.03 m | 0.05 m | **slides** |
| 8% | 0.04 m | 0.04 m | 0.12 m | **slides** |
| 10% | 0.04 m | 0.05 m | **slides** | **slides** |
| 15% | 0.05 m | 0.09 m | **slides** | **slides** |

"Slides" means that all 40 kept going. The wheel sensors can't feel that, since the wheels aren't turning. So on ice, keep hold of the handle and wear the wrist strap.

**Let go at walking pace and it doesn't stop itself.** At 1.2 m/s, all 40 were still rolling after 8 seconds on every slope from 1% up. At a slow 0.6 m/s it stopped itself on dry slopes up to 8%, after as much as 3 m, and got away at 10%. The pins can't go in at that speed. Stop first, press the button, and then let go.

These distances assume a pin that is free 0.15 s after the command, and rear tyres that slow it at 0.30 g dry, 0.21 g wet, 0.10 g on packed snow and 0.05 g on ice with both wheels held. None of that has been measured.

## The lock

Each rear wheel carries a steel disc with 20 slots, 50 mm from the axle. A gearmotor turns a cam that lets a sprung 8 mm pin into a slot, or pulls it back. The cam holds either way without power, so a flat battery leaves the pins where they were. A knob on each lock moves its pin by hand.

A slot is 10 mm wide and the next one is 39 mm of rolling away. So the pin goes straight in only about one time in eight. Otherwise it rests against the disc and drops in when the wheel starts to turn. The firmware counts that as locked. If the wheel has turned 20 cm and no pin has gone in, it sounds the buzzer.

| Signal | From | Why |
|---|---|---|
| Pin fully in, pin fully out | A ring magnet on the pin and two hall switches | Shows that a pin moved, and whether it found a slot |
| Wheel movement | An inductive sensor facing the slots, one pulse per 39 mm | Speed and rolling away. The first pulse shows only that it moved, not how fast (`firmware/core/wheel.c`) |
| Hand | Pressure strips under the handle's leather, front and back | Meant to feel a hand through mittens, wherever it holds |
| Key | Bluetooth distance to a paired phone or fob | |

On a Cortex-M4F the firmware core needs 10 KB of program memory and 24 KB of RAM. In the emulator, which counts instructions and not clock cycles, a scan takes about 125,000 instructions and at most 144,000. The emulated chip and the PC make the same decisions at the same moments from the same serial data.

## Results

All of this is simulation. People walk with a jointed-leg gait at random speeds and step lengths. The LiDAR model has range noise, missed and stray echoes, the time it takes to turn, and the shadows of the frame. In winter runs it also has falling snow at four strengths including none, slush on the window, thicker legs, shorter steps that slip up to 3 cm, and heaps of snow. The settings were chosen on other random seeds than the ones scored here.

An approach counts as right if the pins were let go before the person was within 0.5 m of the stroller. For the rest, right means that it didn't lock.

| Situation | Should | In snow | 95% range | Dry | 95% range | Distance in snow when the pins were let go: median, and 1 in 20 closer than |
|---|---|---|---|---|---|---|
| Somebody walks up | Lock | 99.3% | 97.6 to 99.8% | 100% | 98.7 to 100.0% | 1.66 m, 1.15 m |
| ...slowly | Lock | 100% | 98.7 to 100.0% | 100% | 98.7 to 100.0% | 1.17 m, 0.84 m |
| ...running | Lock | 94.7% | 91.5 to 96.7% | 99.0% | 97.1 to 99.7% | 2.58 m, 0.47 m |
| A child walks up | Lock | 99.7% | 98.1 to 99.9% | 100% | 98.7 to 100.0% | 1.18 m, 0.81 m |
| Somebody in a long skirt walks up | Lock | 100% | 98.7 to 100.0% | 100% | 98.7 to 100.0% | 1.10 m, 0.82 m |
| Somebody stands about, then comes | Lock | 99.0% | 97.1 to 99.7% | 100% | 98.7 to 100.0% | 1.16 m, 0.75 m |
| One of a passing crowd comes over | Lock | 99.0% | 97.1 to 99.7% | 99.3% | 97.6 to 99.8% | 1.56 m, 0.95 m |
| Somebody walks past | Stay free | 100% | 98.7 to 100.0% | 100% | 98.7 to 100.0% |  |
| ...runs past | Stay free | 98.7% | 96.6 to 99.5% | 100% | 98.7 to 100.0% |  |
| A crowd walks past | Stay free | 99.0% | 97.1 to 99.7% | 100% | 98.7 to 100.0% |  |
| Somebody stands about nearby | Stay free | 95.0% | 91.9 to 96.9% | 96.3% | 93.6 to 97.9% |  |
| The parent steps away | Stay free | 100% | 98.7 to 100.0% | 100% | 98.7 to 100.0% |  |
| Nobody there | Stay free | 100% | 98.7 to 100.0% | 100% | 98.7 to 100.0% |  |
| Somebody brushes past at 0.45 to 1 m | Either | Locked 28.3% | | Locked 7.0% | |  |
| A dog trots up | Either | Locked 96.3% | | Locked 99.7% | | 0.17 m, 0.00 m |
| A ball rolls up | Either | Locked 100% | | Locked 100% | | 1.19 m, 0.75 m |
| A trolley rolls up | Either | Locked 100% | | Locked 100% | | 1.10 m, 0.60 m |

Over all approaches in snow, **98.8%** were caught in time, and dry 99.8%. Over everything that should have been left alone, **1.2%** locked needlessly in snow, and 0.6% dry. The settings were fixed before these runs, on other seeds, and each set was scored once. Runners in snow are the weak spot: they give the fewest scans, and snow hides some of those.

## Limits

- **Real snow, sunlight, rain, black trousers and glass are untested.** The model has snow and noise, but how a real STL-19P sees snowflakes is my guess. This is the biggest open question.
- **Ice beats any wheel lock.** In the model, locked tyres slide from a slope of about 5% on ice and 10% on packed snow.
- **A footmuff can get too warm.** Feel the child's neck, above all indoors. The cloth near the child's face must never be able to close, and it has to be flame-retardant.
- **With a flat battery there is only the knobs.** One on each rear wheel, by hand.
- **It looks at one height.** It misses anything that doesn't cross 27 cm, such as a crawling child or a step up.
- **It can't tell who is coming.** Friends lock it as well as strangers, and so do most dogs and balls. That costs the parent one half-second press.
- **The key works by distance.** While the parent is within about 2 m, anybody who holds the grip and presses the button can release it.
- **The knobs work for everybody.** They have to, for a flat battery, so the lock slows a thief down rather than stopping one.
- **The automatic lock isn't a parking brake.** Let go while walking downhill, even gently, and it gets away. The wrist strap is there for that. On a steep slope, a lock while it rolls backwards could tip it over, so park across the slope.
- **The board software isn't written.** The core runs, but there are no drivers yet for the motor, Bluetooth pairing, buzzer or lights.
- **It isn't certified.** A stroller for sale has to meet standards such as EN 1888-1 in Europe, or [16 CFR part 1227](https://www.cpsc.gov/Business--Manufacturing/Business-Education/Business-Guidance/Carriages-and-Strollers) in the US. Nothing here has been checked against them.

## What to do next

1. **Record real scans first.** Put the scanner on a stand at 27 cm, outdoors, in falling snow, low sun and rain, and have people walk up and past. Replay the recordings through this firmware. It is cheap, needs no stroller, and shows whether the idea holds.
2. **Build one lock on a bench.** Measure how long the pin takes, whether it catches at 0.4 m/s and 1 m/s, and what breaks it. Then do it again after a night in the freezer, wet with salt water.
3. **Build the frame, with a weight in the seat and never a child.** Try the slopes, kerbs and tipping, on dry ground, snow and ice.
4. **Then have a test lab** look at it before anybody rides in it.
