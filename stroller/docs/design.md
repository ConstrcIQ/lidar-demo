# How the footstep-lock stroller works

1. [What it does](#what-it-does)
2. [Where to mount the LiDAR](#where-to-mount-the-lidar)
3. [Finding footsteps](#finding-footsteps)
4. [When it locks and lets go](#when-it-locks-and-lets-go)
5. [The lock](#the-lock)
6. [Results](#results)
7. [Limits](#limits)
8. [What to do next](#what-to-do-next)

## What it does

The parent parks the stroller and lets go of the handle. From then on a 2D LiDAR under the seat measures the distance to everything around it, 500 points per turn and 10 turns a second, in one flat plane at shin height. The firmware picks out people by their legs, finds each footstep, and works out whether the person is on the way to the stroller. If so, it lets a pin into each rear wheel. To take the pins out again, the parent holds the handle and presses the lock button for half a second, with their paired phone or fob nearby.

The same button locks the wheels by hand. **Press it before you let go**, above all on a slope. The automatic lock is there for the times when nobody did.

It stops the stroller from being wheeled away. It doesn't stop anyone from lifting it or taking the child out.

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
2. **Group and follow.** Neighbouring echoes form a leg or a pair of legs. A Kalman filter follows each person's position and speed.
3. **Find the steps.** A footstep is a foot that stands still while its owner keeps moving: the body has gone on by at least 15 cm while the foot moved less than 6.5 cm. A ball or a trolley doesn't do that.
4. **Judge.** It locks on footsteps when the person has taken two steps closer (one if running), their path passes within 45 cm of the stroller, and they would arrive within 1.4 s or are already within 80 cm. Their direction must also be known well enough, and they must have been seen in most recent scans, so that dust or a stray echo doesn't lock it.

There are two backstops that need no footsteps. Anything that would hit the stroller within 0.9 s locks it, and so does anything that stays within 35 cm once the parent has stepped away. A long skirt that hides the feet is mostly caught by the first one.

## When it locks and lets go

The code is `fg_tick`. These rules come before anything the LiDAR says, and each has a test.

- **While the parent holds the handle, only the button locks it.** Losing the key signal, the LiDAR or the battery changes nothing.
- **It never lets go by itself.** On a slope, that would send it rolling.
- **Letting go takes a hand, a key and a press.** A touch on the grip isn't enough, even with the parent's phone nearby, because that could be a brother or sister while the parent sits next to them. If the phone is dead, holding grip and button for ten seconds also works, with the buzzer sounding the whole time.
- **It also locks** if somebody without the key grips the handle, if it rolls with no hand on it, if the LiDAR goes silent, if the battery is low, or from the app.
- **It doesn't grab a stroller that is moving fast.** Above 0.4 m/s it sounds the buzzer, and locks once it is slow enough. If it is gathering speed with no hand on it, the limit is 0.5 m/s. Higher than that, a sudden lock while rolling backwards could tip it over.
- **A power cut changes nothing.** If the pins are in when the power comes back, it stays locked. If they are out, it first checks for half a second whether somebody is pushing.

`tests/test_wheels.py` lets go of the handle on a slope, with the wheel sensor's coarse pulses and pins that need a slot. This is how far it rolled before it stopped, 60 times on each slope:

| Slope | Let go without locking: median, longest | Button pressed first: longest |
|---|---|---|
| 3% | 0.08 m, 0.11 m | 0.03 m |
| 5% | 0.11 m, 0.15 m | 0.03 m |
| 8% | 0.20 m, 0.22 m | 0.03 m |
| 10% | 0.26 m, 0.28 m | 0.04 m |
| 12% | 26 of 60 got away | 0.04 m |

These distances assume a pin that is free 0.15 s after the command, and tyres that grip at 0.35 g. Neither has been measured.

## The lock

Each rear wheel carries a steel disc with 20 slots, 50 mm from the axle. A gearmotor turns a cam that lets a sprung 8 mm pin into a slot, or pulls it back. The cam holds either way without power, so a flat battery leaves the pins where they were. A knob on each lock moves its pin by hand.

A slot is 10 mm wide and the next one is 39 mm of rolling away. So the pin goes straight in only about one time in eight. Otherwise it rests against the disc and drops in when the wheel starts to turn. The firmware counts that as locked. If the wheel has turned 20 cm and no pin has gone in, it sounds the buzzer.

| Signal | From | Why |
|---|---|---|
| Pin fully in, pin fully out | A ring magnet on the pin and two hall switches | Shows that a pin moved, and whether it found a slot |
| Wheel movement | An inductive sensor facing the slots, one pulse per 39 mm | Speed and rolling away. The first pulse shows only that it moved, not how fast (`firmware/core/wheel.c`) |
| Hand | A touch sleeve on the handle | |
| Key | Bluetooth distance to a paired phone or fob | |

On a Cortex-M4F the firmware core needs 7.4 KB of program memory and 21 KB of RAM. In the emulator, which counts instructions and not clock cycles, a scan takes about 65,000 instructions and at most 73,000. The emulated chip and the PC make the same decisions at the same moments from the same serial data.

## Results

All of this is simulation. People walk with a jointed-leg gait at random speeds and step lengths. The LiDAR model has range noise, missed and stray echoes, the time it takes to turn, and the shadows of the frame. The settings were chosen on other random seeds than the ones scored here.

An approach counts as right if the pins were let go before the person was within 0.5 m of the stroller. For the rest, right means that it didn't lock.

| Situation | Should | Did | 95% range | Distance when the pins were let go: median, and 1 in 20 closer than |
|---|---|---|---|---|
| Somebody walks up | Lock | 100% | 98.7 to 100.0% | 1.70 m, 1.25 m |
| ...slowly | Lock | 100% | 98.7 to 100.0% | 1.23 m, 0.94 m |
| ...running | Lock | 97.7% | 95.3 to 98.9% | 2.55 m, 1.10 m |
| A child walks up | Lock | 100% | 98.7 to 100.0% | 1.28 m, 0.85 m |
| Somebody in a long skirt walks up | Lock | 100% | 98.7 to 100.0% | 1.06 m, 0.79 m |
| Somebody stands about, then comes | Lock | 99.0% | 97.1 to 99.7% | 1.16 m, 0.62 m |
| One of a passing crowd comes over | Lock | 99.3% | 97.6 to 99.8% | 1.64 m, 1.13 m |
| Somebody walks past | Stay free | 100% | 98.7 to 100.0% |  |
| ...runs past | Stay free | 99.7% | 98.1 to 99.9% |  |
| A crowd walks past | Stay free | 99.7% | 98.1 to 99.9% |  |
| Somebody stands about nearby | Stay free | 97.3% | 94.8 to 98.6% |  |
| The parent steps away | Stay free | 100% | 98.7 to 100.0% |  |
| Nobody there | Stay free | 100% | 98.7 to 100.0% |  |
| Somebody brushes past at 0.45 to 1 m | Either | Locked 10% | |  |
| A dog trots up | Either | Locked 100% | | 1.54 m, 0.83 m |
| A ball rolls up | Either | Locked 100% | | 1.17 m, 0.80 m |
| A trolley rolls up | Either | Locked 99.7% | | 0.99 m, 0.69 m |

Over all approaches, **99.4%** were caught in time. Over everything that should have been left alone, **0.6%** locked needlessly.

This was the second unseen test. The first one showed locks with nobody there in 11 of 300 runs. I fixed that with the rule that somebody must be seen in most recent scans, and scored this one on new seeds. The lock rules changed once more afterwards, for the pins and slopes. That doesn't touch the detection, and a repeat on the same seeds gave the same numbers.

## Limits

- **Real sunlight, rain, leaves, black trousers and glass are untested.** The model has noise, but it is my guess at the noise. This is the biggest open question.
- **It looks at one height.** It misses anything that doesn't cross 27 cm, such as a crawling child or a step up.
- **It can't tell who is coming.** Friends lock it as well as strangers, and so do most dogs and balls. That costs the parent nothing more than taking the handle.
- **The key works by distance.** While the parent is within about 2 m, anybody who holds the grip and presses the button can release it.
- **The knobs work for everybody.** They have to, for a flat battery, so the lock slows a thief down rather than stopping one.
- **The automatic lock isn't a parking brake.** Let go without pressing the button on a slope steeper than about 10%, or while walking fast downhill, and it can get away. The wrist strap is there for that.
- **The board software isn't written.** The core runs, but there are no drivers yet for the motor, Bluetooth pairing, buzzer or lights.
- **It isn't certified.** A stroller for sale has to meet standards such as EN 1888-1 in Europe, or [16 CFR part 1227](https://www.cpsc.gov/Business--Manufacturing/Business-Education/Business-Guidance/Carriages-and-Strollers) in the US. Nothing here has been checked against them.

## What to do next

1. **Record real scans first.** Put the scanner on a stand at 27 cm, outdoors, in sun, shade and rain, and have people walk up and past. Replay the recordings through this firmware. It is cheap, needs no stroller, and shows whether the idea holds.
2. **Build one lock on a bench.** Measure how long the pin takes, whether it catches at 0.4 m/s and 1 m/s, and what breaks it.
3. **Build the frame, with a weight in the seat and never a child.** Try the slopes, kerbs and tipping.
4. **Then have a test lab** look at it before anybody rides in it.
