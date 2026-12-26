# Every solution, compared with its alternatives

Each part of the stroller was weighed against other ways of doing the same job. "Best" here means the best of the options listed, on the numbers given. Nothing has been built, so the last column says what each choice rests on:

- **Simulated:** run through the real firmware in the simulator.
- **Calculated:** hand calculation or strength analysis.
- **Source:** a datasheet or study, linked under the table.
- **Judged:** experience and reasoning, no numbers behind it.

## Summary

| # | Solution | Before | Now | Changed? | Rests on |
|---|---|---|---|---|---|
| 1 | [Stopping the wheels](#1-stopping-the-wheels) | Pin in a slotted disc | Drum brake in each rear hub | **Yes** | Simulated |
| 2 | [Moving the brake](#2-moving-the-brake) | Gearmotor and self-holding cam | Same, and a reserve capacitor | **Added** | Calculated |
| 3 | [How hard it brakes](#3-how-hard-it-brakes) | As hard as the tyres grip | 7 N·m per wheel, set by a spring | **Yes** | Calculated |
| 4 | [When a hand is gone](#4-when-a-hand-is-gone) | Warned first, and only stopped it when slow | Brakes after 0.3 s, at any speed | **Yes** | Simulated |
| 5 | [Braking by hand](#5-braking-by-hand) | A knob on each wheel | One lever at the handle | **Yes** | Judged |
| 6 | [Noticing people](#6-noticing-people) | Footsteps | Same | No | Simulated |
| 7 | [The sensor](#7-the-sensor) | STL-19P LiDAR | Same, in a sealed pod | No | Source |
| 8 | [Sensor height](#8-sensor-height) | 270 mm | 340 mm | **Yes** | Simulated |
| 9 | [Runners in snow](#9-runners-in-snow) | New tracks assumed slow | Assumed to be able to run | **Yes** | Simulated |
| 10 | [Sliding on ice](#10-sliding-on-ice) | Not noticed | Buzzer and red light | **Added** | Simulated |
| 11 | [Feeling the hand](#11-feeling-the-hand) | Pressure strips | Same | No | Judged |
| 12 | [The parent's key](#12-the-parents-key) | Bluetooth distance | Ultra-wideband fob | **Yes** | Source |
| 13 | [Wheels](#13-wheels) | 250 and 180 mm | 312 and 250 mm | **Yes** | Calculated |
| 14 | [Suspension](#14-suspension) | None | Steel C-springs and straps | **Yes** | Calculated |
| 15 | [Where the child is](#15-where-the-child-is) | A seat | A flat body with a lifting backrest | **Yes** | Judged |
| 16 | [Battery](#16-battery) | Two lithium-ion cells | Same | No | Calculated |
| 17 | [Processor](#17-processor) | Cortex-M4F | Same | No | Simulated |
| 18 | [Frame](#18-frame) | Bolted aluminium tubes | One welded aluminium frame | **Yes** | Calculated |

## 1. Stopping the wheels

The old pin could only go into its slot below about 1 m/s, so a stroller let go at walking pace kept rolling.

| | Pin in a disc | Brake disc and pads | **Drum brake in the hub** | Motor as a brake |
|---|---|---|---|---|
| Let go at 1.2 m/s on a 5% wet slope | Still rolling after 8 s | Stops | **Stops in 1.2 m** | Stops, if it has power |
| Holds with a flat battery | Yes | Yes | **Yes** | No |
| Snow, slush and ice | Slots fill up | Disc gets wet and icy | **Closed inside the hub** | Closed |
| Can be bought | No | Yes | **Yes, on attendant wheelchairs** | Yes, heavy and costly |

The drum brake wins. It is heavier than a pin, and it wears, so the firmware sounds the buzzer if the wheels haven't stopped within 3 seconds or turn more than 20 cm afterwards.

This is the longest it rolled in 20 simulated runs, with the drum brakes:

| Ground | Slope | Let go standing | At 0.6 m/s | At 1.2 m/s, walking | At 3 m/s, running |
|---|---|---|---|---|---|
| Dry | Flat | 0 m | 0.34 m | 0.85 m | 3.3 m |
| Dry | 5% | 0.13 m | 0.50 m | 1.15 m | 4.3 m |
| Dry | 10% | 0.24 m | 0.78 m | 1.68 m | 6.0 m |
| Dry | 15% | 0.42 m | 1.41 m | 2.85 m | 8.7 m |
| Wet | 5% | 0.14 m | 0.51 m | 1.17 m | 4.4 m |
| Wet | 10% | 0.24 m | 0.81 m | 1.74 m | 6.3 m |
| Wet | 15% | 0.45 m | 1.51 m | 3.07 m | 9.5 m |
| Packed snow | Flat | 0 m | 0.38 m | 1.05 m | 4.7 m |
| Packed snow | 5% | 0.16 m | 0.69 m | 1.75 m | 7.5 m |
| Packed snow | 10% | 0.50 m | 1.87 m | 4.45 m | **slides** |
| Ice | Flat | 0 m | 0.49 m | 1.57 m | 8.2 m |
| Ice | 5% | 0.38 m | 2.34 m | **slides** | **slides** |
| Ice | 8% and up | **slides** | **slides** | **slides** | **slides** |

It assumes 42 kg in all, brakes that press 0.15 s after the command, and tyres that give 0.30 g dry, 0.21 g wet, 0.12 g on packed snow and 0.05 g on ice with both rear wheels held. None of that has been measured. A [Swedish tyre study](https://lup.lub.lu.se/search/files/4590032/8627412.pdf) found 0.08 to 0.10 on ice for car winter tyres.

## 2. Moving the brake

| | Magnet that holds it off | Solenoid | Servo | **Gearmotor and cam** |
|---|---|---|---|---|
| Power while walking | About 10 W, so the battery lasts 2 hours or so | None if it latches | Some, all the time | **None** |
| Power goes while walking | Brakes hard in the parent's hands | Stays as it was | Goes slack | **Stays as it was** |
| At -10 °C | Works | Works | Grease stiffens | **Grease stiffens, so it needs a cold-rated one** |

The cam wins, but it has one weakness: if the battery is pulled out or dies suddenly while somebody is pushing, the brakes would stay off. Two small capacitors now carry the controller, scanner and motors for about 10 seconds. The firmware treats that as a low battery and brakes as soon as no hand is on the handle.

## 3. How hard it brakes

Braked too hard while it rolls backwards, a pram tips over. Braked too softly, it creeps. A spring sets the force, so neither the firmware nor a frozen motor can make it harder.

| Torque per wheel | Slope it holds | Slowing down | Share of what tips it, 15 kg child lying | 4 kg baby | Empty |
|---|---|---|---|---|---|
| 4 N·m | 12% | 0.12 g | 34% | 43% | 55% |
| **7 N·m** | **22%** | **0.22 g** | **59%** | **75%** | **96%** |
| 8.5 N·m, as first drawn | 26% | 0.26 g | 71% | 91% | 116% |
| 14 N·m | 43%, but the tyres slide first | 0.44 g | 118% | 151% | 192% |

The first version had 8.5 N·m from the spring and up to 11 more from the hand brake, on the same arm. Together that was far past tipping if it rolled backwards on dry ground. Now both are set to 7 N·m, and the hand brake's cable pushes back on the spring lever, so the wheel gets whichever is stronger and not the sum. A bag on the handle lowers the tipping limit, so nothing may hang there.

## 4. When a hand is gone

Roll after letting go at 1.2 m/s, longest of 10:

| Wait before braking | Flat, wet | 5%, wet | 10%, wet | 5%, packed snow |
|---|---|---|---|---|
| 0.15 s | 0.71 m | 0.95 m | 1.38 m | 1.48 m |
| **0.3 s** | **0.86 m** | **1.17 m** | **1.74 m** | **1.75 m** |
| 0.6 s | 1.17 m | 1.68 m | 2.62 m | 2.35 m |
| 1.0 s | 1.56 m | 2.43 m | 3.98 m | 3.23 m |

0.3 s is a compromise. Shorter stops it sooner, but then changing hands could set it off. A hand that slips for 0.2 s changes nothing. It has to be tried with real mittens, because a hand the strips don't feel now brakes the stroller while it is being pushed.

## 5. Braking by hand

The knobs sat on the wheels, so using them meant letting go and bending down to a stroller that might roll. A lever at the handle works on both wheels with the hand still on, needs no power, and has a catch for parking. The big button stays as the everyday way.

## 6. Noticing people

Forty runs of each situation, dry and in snow:

| Rule | Caught in time, dry | In snow | Locked needlessly, dry | In snow |
|---|---|---|---|---|
| Anything new within 1.0 m | 83.5% | 77.0% | 3.8% | 10.0% |
| Anything new within 1.6 m | 98.5% | 87.0% | 45.0% | 45.0% |
| Anything new within 2.4 m | 99.5% | 89.0% | 66.9% | 60.0% |
| **Footsteps closing in, two steps** | **100%** | **99.0%** | **0.6%** | **3.8%** |
| Footsteps, one step | 100% | 99.0% | 1.2% | 3.8% |
| Footsteps, three steps | 100% | 99.0% | 0.6% | 3.1% |

Footsteps win clearly. Two or three steps do equally well here, and two act earlier.

## 7. The sensor

| | Camera | Radar | Ultrasound | **2D LiDAR** |
|---|---|---|---|---|
| Sees who it is | Yes, so it isn't private | No | No | **No** |
| Sees single feet | Yes, in good light | Hardly | No | **Yes** |
| Works in the dark | Poorly | Yes | Yes | **Yes** |
| Works in snow | Poorly | Best | Poorly | **With a filter** |

Among small LiDARs:

| | [STL-19P](https://files.waveshare.com/wiki/D500-LiDAR-Kit/LDROBOT_STL-19P_Datasheet_EN_v1.0(1).pdf) | [RPLIDAR C1](https://waveshare.com/wiki/RPLIDAR_C1) | [RPLIDAR S2](https://www.slamtec.com/en/S2/Spec) |
|---|---|---|---|
| Rated from | -10 °C | -10 °C | -10 °C |
| Sealed | Dust only (IP5X) | Not stated | Dust and water jets (IP65) |
| Bright light | [60,000 lux](https://www.waveshare.com/wiki/D500_LiDAR_Kit) | Not found | 80,000 lux |
| Power | 1.45 W | 1.15 W | 2 W or more |

The STL-19P stays for the prototype because it is small and draws little, but it needs its own sealed pod and window. If it does badly in real snow or sun, the S2 is the one to try next. **None of them is rated below -10 °C.**

## 8. Sensor height

The plane has to be above the wheels, and the wheels grew. All heights caught as many people in time, within a few percent, but the share recognised by their footsteps fell:

| Height | By footsteps, dry | In snow |
|---|---|---|
| 270 mm | 93% | 86% |
| **340 mm** | **82%** | **72%** |
| 400 mm | 68% | 56% |

The rest were caught by the rules for touch and collision. 340 mm is the lowest that clears a 312 mm wheel.

## 9. Runners in snow

They are the hardest to catch, because they are seen in the fewest scans. The tracker used to assume that a new track moves at up to about 2 m/s, and fell behind. Out of 240 simulated runners in snow:

| | In time | Other situations left alone, of 720 |
|---|---|---|
| As it was | 231 | 711 |
| **New tracks may run** | **235** | **711** |
| Quicker reactions all round | 236 | 705 |

## 10. Sliding on ice

With the wheels held, the wheel sensors say that it stands still, even while it slides down a slope. Now the firmware also checks whether the surroundings go by. After three seconds of that it sounds the buzzer and shows red. In 360 winter runs with a locked stroller that didn't slide, waiting two seconds gave 5 false alarms. Waiting three gave none in the 120 runs with crowds, which is where they had been. It needs something to see, so it doesn't work in an empty field.

## 11. Feeling the hand

| | Touch sensor | Bar that must be squeezed | **Pressure strips, front and back** |
|---|---|---|---|
| Thick mittens | Often fails | Works | **Should work** |
| Wet leather | Feels a hand that isn't there | Works | **Works** |
| An hour's walk | Easy | Tiring | **Easy** |

The strips stay. The bar is the fallback if real mittens defeat them. A stuck strip is caught by the rule that locks after a minute at a standstill.

## 12. The parent's key

| | Bluetooth distance | **Ultra-wideband** |
|---|---|---|
| Typical error | [About a metre](https://digital.wpi.edu/downloads/jd473004c?locale=zh), more with a [body in between](https://www.arxiv.org/abs/2101.09075v1) | [Under 20 cm between phones in one study](https://ar5iv.labs.arxiv.org/html/2303.11220), though not always reliable |

With Bluetooth, a parent two metres away and one five metres away can look the same. A fob is the main key, because it works with any phone.

## 13. Wheels

| | 180 mm | 250 mm | 312 mm | Bigger |
|---|---|---|---|---|
| Push to get over a 20 mm ridge of ice, as a share of the load on the wheel | 0.81 | **0.65 front** | **0.56 rear** | Less |
| Sealed brake hubs to buy | No | Few | **Yes** | Yes |

Classic prams have larger wheels still, up to 350 mm and more. Then the scanner would have to move up again, where it sees fewer footsteps, so 312 mm is where the two meet.

## 14. Suspension

Shaking passed on to the child at walking pace over cobbles 170 and 115 mm apart. Below 1 is calmer than the ground, above 1 is worse:

| Spring | Sinks with a child in | 170 mm cobbles | 115 mm cobbles |
|---|---|---|---|
| Foam tyres alone, about 8 Hz | 4 mm | 3.0 | 1.3 |
| Short rubber blocks, 5 Hz | 10 mm | 1.0 | 0.35 |
| **C-springs, 3 Hz** | **28 mm** | **0.27** | **0.13** |

With a child in, the steel sees about 300 MPa, and 520 to 540 MPa when the body is pushed down onto its stops. It gives at 1,200 MPa. Two separate hand calculations agree on that, but the model's own strength test can't handle a spring that hangs from a strap, so load one and measure it before use. Wear over years hasn't been worked out.

Steel C-springs with straps also need no oil and don't stiffen in the cold. The straps are webbing inside leather, because leather alone stretches and rots when it is wet and salty.

## 15. Where the child is

Danish babies often nap outdoors in the pram, and that needs a flat, firm mattress. So the seat became a deep body. It lies flat from birth, and the backrest lifts for a child who can sit.

## 16. Battery

| | Lithium-ion, 24.5 Wh | Lithium iron phosphate | Lead-acid |
|---|---|---|---|
| In the cold | Loses about a third at -10 °C, assumed | Loses more | Loses about as much |
| Weight | **120 g** | About 250 g | About 800 g |

It should watch for about 12 hours at 20 °C and 9 hours at -10 °C. Switching the scanner off two seconds out of three would triple that, but a runner covers up to 7 m in those two seconds. So it stays on. No lithium battery should be charged below freezing, so the charger has a temperature sensor, and the pack comes out to charge indoors.

## 17. Processor

One scan takes about 125,000 instructions, ten times a second, which is a few percent of what a 64 MHz Cortex-M4F does. A smaller chip without floating point could do it at perhaps ten times the load, and would save little next to the scanner's 1.45 W.

## 18. Frame

| | Bolted aluminium | **Welded aluminium** | Steel tube |
|---|---|---|---|
| Weight | About 1 kg more than welded, in plugs, saddles and screws | **Least of the three** | Most |
| Rust from road salt | None in the tubes | **None** | Yes, wherever the coating chips |
| To make | Hand tools | **A welder, and hardening again afterwards** | A welder |

The four legs that cross the scanner's view are flat, 14 mm thick, and point straight at it, so each hides only about 2 degrees.

## What the comparison can't settle

- How the scanner sees real snowflakes, low sun and black trousers.
- How the drum brakes and their grease behave at -10 °C, wet with salt water.
- Whether the strips feel a hand in thick mittens.
- How the tyres grip on real packed snow and ice.

Those four need hardware. The first can be tried with only the scanner and a stand.
