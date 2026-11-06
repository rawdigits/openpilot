# yeet-angle longitudinal tuning

Implementation: `openpilot/selfdrive/controls/lib/longitudinal_mpc_lib/long_mpc.py`.

| Parameter | xnor `5d22bdad0` | yeet-angle |
|---|---:|---:|
| A_CHANGE_COST | 200 | 100 |
| DANGER_ZONE_COST | 100 | 60 |
| LEAD_DANGER_FACTOR | 0.75 | 0.85 |
| T_FOLLOW aggressive (personality 0) | 1.25 s | 0.60 s |
| T_FOLLOW standard (personality 1) | 1.45 s | 1.10 s |
| T_FOLLOW relaxed (personality 2) | 1.75 s | 1.80 s |
| COMFORT_BRAKE | 2.5 m/s² | 3.0 m/s² |
| STOP_DISTANCE | 6.0 m | 3.0 m |
| Rivian stop speed (yeetfollow `vEgoStopping`) | 0.3 m/s | 0.25 m/s |

The bridge supplies absolute personality values through the existing
`LongitudinalPersonality` param. Standard is the base's default. Legacy Rivian
levels map to 0 / 1 / 2 / 2; the TCM bridge owns that conversion.

These are the yeetfollow source-tip values, including the inherited `40955a998`
3 m stop distance and 3 m/s² comfortable braking (automotive/openpilot#4). The
1.8 m/s² `CRUISE_MAX_ACCEL` has no equivalent: this base has no MPC cruise
obstacle, and the cruise acceleration limit table (`A_CRUISE_MAX_VALS`) is the
same as yeetfollow's. See `PARITY.md`. Lower acceleration-change cost permits faster acceleration changes;
these constants alone do not establish driving behavior. See `ANGLE_PORT_NOTES.md`
for source commits, verification and the remaining vehicle validation.

## Rivian hard braking for a lead (yeet-angle-brake)

Ryan, 2026-11-06 (route `000000bf--1167b1038a` seg 9): at 79 mph a slower lead cut the gap to 22-25 m, the planner sat
at the -3.5 m/s² cap for ~1 s, the truck delivered -3.17, and Ryan braked at -5.6 to -7.4. Rivian now brakes down to
-6.5 m/s² (~0.66 g), and only when the MPC brakes for a present lead.

| Limit | Before | Now |
|---|---:|---:|
| panda `RIVIAN_LONG_LIMITS.min_accel` (`safety/modes/rivian.h`) | -350 | -650 (1/100 m/s²) |
| `CarControllerParams.ACCEL_MIN` (`car/rivian/values.py`, carcontroller clip) | -3.5 | -6.5 |
| longcontrol PID clip (`get_pid_accel_limits`, Rivian override in `car/rivian/interface.py`) | -3.5 | -6.5 |
| MPC `a_min` and `min_x_lead` clip (`long_mpc.py`), with a present lead | -3.5 | -6.5 |
| planner output clip (`longitudinal_planner.py`), MPC lead source | -3.5 | -6.5 |
| excessive-actuation check (`selfdrived/helpers.py`) | -7.0 | -10.0 (same 3.5 margin past the car's limit) |

These stay as they were: `ACCEL_MIN` -3.5 in `opendbc/car/interfaces.py` (every other brand), `A_CRUISE_MIN` -1.2 and the
cruise jerk limit, `COMFORT_BRAKE` 3.0, all MPC costs and T_FOLLOW, and `ACCEL_MAX`.

How the extra braking is kept to the lead case (`drive_helpers.get_lead_accel_min(CP)`, -6.5 for Rivian, `ACCEL_MIN` otherwise):
- The MPC's lower bound is -6.5 only if radard reports a present lead (`leadOne`/`leadTwo.present`). Without one, the
  MPC follows its fake far lead and is bounded at -3.5. `mpc.a_min` is -6.5 only if the lead the MPC follows is present.
- In the planner, each source is clipped to its own floor before the min: MPC `mpc.a_min`, cruise and e2e
  (experimental-mode model accel) `ACCEL_MIN`. A cruise or set-speed drop, force decel, or the model alone can't go past -3.5.
- The MPC uses the extra range only when its lead costs need it. Normal following still runs on `COMFORT_BRAKE`,
  jerk and a-change costs, so the following-distance and maneuver tests show no change in mild braking.
- longcontrol and the carcontroller only clip to -6.5. They don't produce braking the planner didn't ask for.

Guard tests: `test_ryan_customizations.TestRivianHardBrake` (planner, both Rivian paths), `test_rivian_angle_kit.
test_hard_brake_reaches_can` (CarController → CAN → panda for -6.5) and `safety/tests/test_rivian.py` (`MIN_ACCEL = -6.5`,
`test_hard_brake_limit`).

CAN: `ACM_AccelerationRequest` is 11 bit, scale 0.01, offset -10.24, range [-10.24, 10.23] m/s², so -6.5 encodes
(raw 374). Nothing found shows whether the VDM honors a request below -3.5 or clips it: upstream Rivian (opendbc/panda)
uses -3.5 without a comment, `VDM_AdasDecelLimit` reads a constant 0.01 in the public Gen1/Gen2 CI routes, and the stock
ACM never asks for less than -1.4 m/s² there. Stock AEB brakes through the ESP with `ACM_AebRequest` (0x101,
`ACM_DecelRequest` 0-16 m/s²), not through this interface. xnor's long-kit firmware (`rivian_long_fw.bin.signed`, a black
panda image in gateway mode `RIVIAN_LONGITUDINAL`) contains the upstream Rivian safety mode, with `{max 200, min -350}`
checked on 0x160 in its tx hook. The binary doesn't show whether its gateway path applies that check to frames it forwards.
If it does, the kit path would still drop requests below -3.5. Only a drive shows what the truck delivers below -3.5.
