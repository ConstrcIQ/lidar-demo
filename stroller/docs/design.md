# How the winter pram and its footstep lock work

1. [What it does](#what-it-does)
2. [Made for winter](#made-for-winter)
3. [Where to mount the LiDAR](#where-to-mount-the-lidar)
4. [Finding footsteps](#finding-footsteps)
5. [When it locks and lets go](#when-it-locks-and-lets-go)
6. [The brakes](#the-brakes)
7. [Results](#results)
8. [Limits](#limits)
9. [What to do next](#what-to-do-next)

## What it does

The parent parks the stroller and lets go of the handle. From then on a 2D LiDAR under the body measures the distance to everything around it, 500 points per turn and 10 turns a second, in one flat plane at shin height. The firmware picks out people by their legs, finds each footstep, and works out whether the person is on the way to the stroller. If so, it puts on the drum brakes in both rear wheels. To take the brakes off again, the parent holds the handle and presses the lock button for half a second, with their fob nearby.

The same button brakes by hand, at any speed, and a foot pedal between the rear wheels does so without power. **Brake before you let go**, above all on a slope. If nobody did, the stroller brakes by itself about half a second after the hand leaves, also at walking pace.

Why each part is as it is, and what it was compared with, is in [decisions.md](decisions.md).

It stops the stroller from being wheeled away. It doesn't stop anyone from lifting it or taking the child out.

## Made for winter

| Winter does this | So the stroller has |
|---|---|
| Cold and wind | A deep body with high sides, a big round hood, a quilted apron to chest height, and a firm flat mattress with nothing loose on it. The hood opening is never covered |
| Ruts, ridges of ice and cobbles | Large wheels, and a body that hangs in straps from two long steel springs |
| Dark by four in the afternoon | Reflective piping on the hood, and a light ring on the handle |
| Snow and slush under the wheels | Wide tyres with deep tread on solid foam, so they can't go flat |
| Slush thrown at the sensor and the brakes | Brakes closed inside the hubs, one closed box for the motor and one for the electronics, and a brow over the LiDAR window |
| Mittens | Pressure strips on the front and back of the handle instead of a touch sensor, and a lock button big enough for a mittened thumb |
| Falling snow in front of the LiDAR | A snow filter, see [Finding footsteps](#finding-footsteps) |
| Snow on the LiDAR window | The firmware notices, because it can no longer see its own frame. Parked, it locks |
| A cold battery | An insulated pouch, and a charger that is meant to refuse below 5 °C, because charging a frozen lithium battery can damage it and start a fire |

**Locked wheels still slide on ice.** See the table under [When it locks and lets go](#when-it-locks-and-lets-go).

## Where to mount the LiDAR

The scanner is an LDROBOT STL-19P. Its [datasheet](https://files.waveshare.com/wiki/D500-LiDAR-Kit/LDROBOT_STL-19P_Datasheet_EN_v1.0(1).pdf) gives 5,000 points a second at 10 Hz, and a range from 0.03 m to 12 m on white targets and 8 m on black ones.

It hangs in the middle, under the body, with its plane **340 mm** above the ground. That is just above the wheels, which are 312 mm at the rear and 250 mm at the front. Lower down, the wheels block the view. With an early version of the stroller, whose wheels were 250 and 180 mm, this many of 240 simulated approaches at each height were caught too late:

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

Both studies used an early version of the firmware, so compare the rows with each other and not with the final results. How the height above the wheels matters is in [decisions.md](decisions.md#8-sensor-height).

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

- **While the parent pushes it, only the button and the pedal brake it.** Losing the LiDAR or the charge changes nothing but the light, and losing the fob starts the buzzer after 3 seconds of rolling. That also tells when it rolls away while the grip still feels a hand.
- **It isn't made for running.** Above 2.5 m/s it buzzes. It doesn't brake, because a parent who jogs across a road must not run into the handle. Only if the fob has been out of reach for a second does it brake above 3 m/s, and above 5 m/s it brakes in any case. That catches a stroller that rolls away while a muff, ice or a broken grip strip still feels like a hand. Both rear wheels have to show that speed, so that one bad sensor can't stop it at walking pace. The fob belongs in the parent's pocket and never in the pram.
- **A battery that dies while pushing is heard.** The reserve lasts about 10 seconds, and the buzzer sounds all that time. After that nothing brakes by itself, so hold on and use the pedal. If it is locked when the battery dies, it stays locked, and only the key on the pram frees it.
- **A cut cable to the brakes is heard.** If no brake switch says anything for 1.5 seconds, the light turns red and the buzzer sounds. The motor is cut off too, so nothing brakes by itself then, and only holding on and the pedal help.
- **With no hand on it, it brakes.** Once the hand has been gone for 0.3 seconds, 6 cm of rolling is enough, at any speed.
- **It never lets go by itself.** On a slope, that would send it rolling.
- **Letting go takes a hand, a key and a press.** A touch on the grip isn't enough, even with the parent's fob nearby, because that could be a brother or sister while the parent sits next to them. The grip must also have been empty once since it locked, which shows that it can still tell. If the fob is dead, holding grip and button for ten seconds also works, with the buzzer sounding from the first second on.
- **It also locks** if somebody without the key grips the handle, if the LiDAR goes silent or its window is covered, if the battery is low or gone, or from the app.
- **It doesn't trust the grip for ever.** A wet or broken grip sensor could feel a hand that isn't there. So it locks after standing still for a minute with a hand on it, or 15 seconds if the fob is gone too. After locking itself like that, it takes a 1.5 second press to release, so that a press meant to lock it doesn't set it free. If the grip still hasn't been empty a minute after locking, the light turns red. Then only ten loud seconds free it, and it keeps buzzing until the grip reads empty, because letting go won't brake it.
- **The pedal counts as locked.** It pulls the brakes on past the motor. When both brakes say that they are on without having been told, the motor leaves them on, and from then on releasing takes the usual hand, key and press. One brake alone saying so is taken for a broken switch, and only turns the light red.
- **It checks that the brakes work.** The buzzer sounds and the light turns red if one brake doesn't go on, if the wheels still turn 3 seconds later, or if they turn more than 20 cm once it has stood still.
- **It notices sliding.** If the wheels are held but the LiDAR sees the surroundings go by for three seconds, it sounds the buzzer and shows red.
- **It doesn't take silent wheel sensors for standing still.** If the LiDAR sees the street go by for five seconds while both wheel sensors are quiet, it shows red and buzzes, and brakes when the hand lets go. This and the rule above need something to see, so they don't work between two bare walls. If only one sensor is quiet while the other wheel rolls 3 m, it does the same.
- **It brakes if the program stops.** This part is a separate watchdog chip and not in this code. It restarts the controller, and if that doesn't help, it lets both brakes go on.
- **A power cut changes nothing.** If the brakes are on when the power comes back, they stay on. If they are off, it first checks for half a second whether somebody is pushing. The motor doesn't move in that time.
- **The light tells what it is doing.** Teal: watching. Blinking amber, with beeps: braking, but still rolling. Steady amber: locked and standing still. White: free to push. Red: brush the window, dry the grip or charge soon, and use the pedal. Red with the buzzer: a fault, or sliding. Teal doesn't mean braked, so press the button before letting go, every time. No light: the battery is flat and the button is dead, so use the pedal.

`tests/test_wheels.py` lets go of the handle on slopes and at speed, with the wheel sensor's coarse pulses and brakes that take time. How far it rolls is in [decisions.md](decisions.md#1-stopping-the-wheels). On dry or wet ground it stops from walking pace within 0.9 to 3.1 m, on slopes up to 15%. On packed snow it slides from 15%, and on ice from 5%. When the wheels slide, only holding on helps, so wear the wrist strap.

## The brakes

Each rear wheel has a sealed 70 mm drum brake in its hub, the kind that attendant wheelchairs use. One unit under the body works both. In it, a spring pushes a tilting bar, and the bar pulls each brake's arm through a short cable. A small gearmotor turns a cam that either holds the bar back or lets it go. The bar tilts, so both brakes get the same pull even if one cable has stretched. If a cable breaks, the other brake still gets about half of its force.

The cam stays where it is without power, so a flat battery leaves the brakes as they were. If the battery is pulled out, a reserve capacitor is meant to keep everything running for about 10 seconds, long enough to brake once the hand is gone.

The pedal between the rear wheels turns the same cam towards braking. It works with a flat battery, and it can only put the brakes on. To take them off without power, there is a key on the pram that turns the cam back.

Both brakes hang on one motor, one cam and one spring. If one of those fails, both brakes are lost. The firmware can notice that, but it can't brake then.

| Signal | From | Why |
|---|---|---|
| Brake on, brake off | A hall switch at each end of the tilting bar | Shows that the spring really let go, or was pulled back, on both sides |
| Wheel movement | A magnet ring in each rear hub, 36 pulses a turn, one per 27 mm | Speed and rolling away. The first pulse shows only that it moved, not how fast (`firmware/core/wheel.c`) |
| Hand | Pressure strips under the handle's leather, front and back | Meant to feel a hand through mittens, wherever it holds |
| Key | Ultra-wideband distance to the fob | Within about 2 m |

On a Cortex-M4F the firmware core needs 11 KB of program memory and 24 KB of RAM. In the emulator, which counts instructions and not clock cycles, a scan takes about 125,000 instructions and at most 144,000. The emulated chip and the PC make the same decisions at the same moments from the same serial data.

## Results

All of this is simulation. People walk with a jointed-leg gait at random speeds and step lengths. The LiDAR model has range noise, missed and stray echoes, the time it takes to turn, and the shadows of the frame. In winter runs it also has falling snow at four strengths including none, slush on the window, thicker legs, shorter steps that slip up to 3 cm, and heaps of snow. The settings were chosen on other random seeds than the ones scored here.

An approach counts as right if the brakes were on before the person was within 0.5 m of the stroller. For the rest, right means that it didn't lock.

| Situation | Should | In snow | 95% range | Dry | 95% range | Distance in snow when the brakes were on: median, and 1 in 20 closer than |
|---|---|---|---|---|---|---|
| Somebody walks up | Lock | 99.3% | 97.6 to 99.8% | 100% | 98.7 to 100.0% | 1.63 m, 1.10 m |
| ...slowly | Lock | 100% | 98.7 to 100.0% | 100% | 98.7 to 100.0% | 1.14 m, 0.77 m |
| ...running | Lock | 97.0% | 94.4 to 98.4% | 99.3% | 97.6 to 99.8% | 2.33 m, 1.25 m |
| A child walks up | Lock | 99.0% | 97.1 to 99.7% | 100% | 98.7 to 100.0% | 1.03 m, 0.72 m |
| Somebody in a long skirt walks up | Lock | 99.7% | 98.1 to 99.9% | 100% | 98.7 to 100.0% | 1.06 m, 0.77 m |
| Somebody stands about, then comes | Lock | 99.7% | 98.1 to 99.9% | 100% | 98.7 to 100.0% | 1.12 m, 0.74 m |
| One of a passing crowd comes over | Lock | 99.3% | 97.6 to 99.8% | 98.0% | 95.7 to 99.1% | 1.56 m, 1.05 m |
| Somebody walks past | Stay free | 99.7% | 98.1 to 99.9% | 100% | 98.7 to 100.0% |  |
| ...runs past | Stay free | 100% | 98.7 to 100.0% | 99.7% | 98.1 to 99.9% |  |
| A crowd walks past | Stay free | 97.3% | 94.8 to 98.6% | 99.7% | 98.1 to 99.9% |  |
| Somebody stands about nearby | Stay free | 98.3% | 96.2 to 99.3% | 98.0% | 95.7 to 99.1% |  |
| The parent steps away | Stay free | 100% | 98.7 to 100.0% | 100% | 98.7 to 100.0% |  |
| Nobody there | Stay free | 100% | 98.7 to 100.0% | 99.7% | 98.1 to 99.9% |  |
| Somebody brushes past at 0.45 to 1 m | Either | Locked 30.7% | | Locked 9.3% | |  |
| A dog trots up | Either | Locked 99.3% | | Locked 99.0% | | 0.20 m, 0.00 m |
| A ball rolls up | Either | Locked 99.7% | | Locked 100% | | 1.16 m, 0.78 m |
| A trolley rolls up | Either | Locked 100% | | Locked 100% | | 1.08 m, 0.58 m |

Over all approaches in snow, **99.1%** were caught in time, and dry 99.6%. Over everything that should have been left alone, **0.8%** locked needlessly in snow, and 0.5% dry. The settings were fixed before these runs, on other seeds, and each set was scored once. The brake rules changed after a later safety check, so the same runs were repeated as a check, with exactly the same results. Runners in snow are the weak spot: they give the fewest scans, and snow hides some of those. Crowds in snow come next.

## Limits

- **Real snow, sunlight, rain, black trousers and glass are untested.** The model has snow and noise, but how a real STL-19P sees snowflakes is my guess. This is the biggest open question.
- **Ice beats any brake.** In the model, held wheels slide on ice when it is let go at walking pace on a 5% slope, and from 8% even standing still. On packed snow they slide from 15%.
- **A hand it can't feel brakes it.** If thick mittens defeat the strips in the handle, it stops while it is being pushed. That has to be tried with real mittens.
- **An apron and a deep body can get too warm.** Feel the child's neck, above all indoors. The cloth near the child's face must never be able to close, and it has to be flame-retardant.
- **With a flat battery there is only the pedal,** and the key to go on. Letting go no longer brakes it.
- **One fault can take both brakes out.** They share a motor, a cam, a spring and a cable. It was simpler, and it is a real loss compared with a brake unit at each wheel.
- **Two dead wheel sensors in an open field go unnoticed.** It then doesn't know that it rolls when it is let go. Between houses the LiDAR tells.
- **It is for lying down.** There is no backrest. Once the child pulls up to sit or stand, it is outgrown.
- **It looks at one height.** It misses anything that doesn't cross 34 cm, such as a crawling child or a step up.
- **It can't tell who is coming.** Friends lock it as well as strangers, and so do most dogs and balls. That costs the parent one half-second press.
- **The key works by distance.** While the parent is within about 2 m, anybody who holds the grip and presses the button can release it.
- **A thief is slowed down, not stopped.** Ten seconds with the buzzer sounding frees it for anybody, because a dead fob must not strand a parent.
- **It takes a metre or more to stop from walking pace.** Close to a road or steps that is too much, so hold on or brake first.
- **The board software isn't written.** The core runs, but there are no drivers yet for the motor, fob pairing, watchdog, buzzer or lights. Until somebody has written and tested them, nothing brakes by itself.
- **It isn't certified.** A stroller for sale has to meet standards such as EN 1888-1 in Europe, or [16 CFR part 1227](https://www.cpsc.gov/Business--Manufacturing/Business-Education/Business-Guidance/Carriages-and-Strollers) in the US. Nothing here has been checked against them.

## What to do next

1. **Record real scans first.** Put the scanner on a stand at 34 cm, outdoors, in falling snow, low sun and rain, and have people walk up and past. Replay the recordings through this firmware. It is cheap, needs no stroller, and shows whether the idea holds.
2. **Build one braked wheel on a bench.** Measure its torque and how fast it goes on. Then do it again after a night in the freezer, wet with salt water, and after 10,000 stops.
3. **Build the frame, with a weight in the body and never a child.** Try the slopes, kerbs and tipping, on dry ground, snow and ice.
4. **Then have a test lab** look at it before anybody rides in it.
