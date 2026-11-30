-- VARUNA boat: the scoop servo (MAIN OUT 4) follows the CH5 knob SMOOTHLY, and
-- lifts BY ITSELF when the boat camera sees a bottle come into the scoop.
-- Installed on the Pixhawk's SD card (APM/scripts/scoop.lua) by SETUP_PIXHAWK.bat,
-- with SERVO4_FUNCTION = 94 (Script1) and SCR_ENABLE = 1.
--
-- It moves at most at SCOOP_SPEED % of a servo's full speed, and speeds up / slows
-- down gently (no jerk at the start or the end of a move). CH5 includes the laptop
-- captain's CH5 when it drives in the pool, so that is smooth too.
--
-- Auto scoop: the laptop (boat_hub.py) adds 1 to SCOOP_TRIG when the camera sees
-- plastic come into the scoop. The scoop then goes to SCOOP_LIFT (us), stays there
-- SCOOP_HOLD_S seconds, and goes back to where the knob is. The FS-i6 always wins:
-- moving the CH5 knob during a lift ends it at once. Nothing happens if the knob
-- already holds the scoop up, if SCOOP_AUTO = 0, or with no radio.
--
-- Tune in Mission Planner (Full Parameter List): SCOOP_SPEED 10..100 (50 = half speed),
-- SCOOP_SOFT_S 0..1 (seconds to reach full speed; bigger = softer), SCOOP_AUTO 0/1,
-- SCOOP_LIFT 800..2200, SCOOP_HOLD_S 0.3..10.

local OUT_FUNC = 94          -- Script1 (SERVO4_FUNCTION)
local RC_CHAN = 5            -- the CH5 knob
local DT_MS = 20             -- 50 Hz
local FULL_SPEED_US = 4000   -- a typical servo: ~1000 us of travel in 0.25 s = 4000 us/s
local TABLE_KEY = 61
local KNOB_MOVED_US = 80     -- the knob moved this much during a lift: the pilot takes over
local AT_LIFT_US = 150       -- the knob is this close to SCOOP_LIFT: the scoop is already up
local MAX_LIFT_MS = 12000    -- a lift never lasts longer than this, whatever happens

assert(param:add_table(TABLE_KEY, "SCOOP_", 6), "scoop: could not add parameters")
param:add_param(TABLE_KEY, 1, "SPEED", 50)
param:add_param(TABLE_KEY, 2, "SOFT_S", 0.25)
param:add_param(TABLE_KEY, 3, "AUTO", 1)
param:add_param(TABLE_KEY, 4, "LIFT", 1000)
param:add_param(TABLE_KEY, 5, "HOLD_S", 1.5)
param:add_param(TABLE_KEY, 6, "TRIG", 0)
local P_SPEED = Parameter("SCOOP_SPEED")
local P_SOFT = Parameter("SCOOP_SOFT_S")
local P_AUTO = Parameter("SCOOP_AUTO")
local P_LIFT = Parameter("SCOOP_LIFT")
local P_HOLD = Parameter("SCOOP_HOLD_S")
local P_TRIG = Parameter("SCOOP_TRIG")

local pos = nil              -- us, where the servo is now
local vel = 0.0              -- us/s
local last_trig = P_TRIG:get() -- a value left from before a reboot never fires
local lift = nil             -- the running auto lift: {knob, started, held_from}

local function clamp(x, lo, hi)
  if x < lo then return lo end
  if x > hi then return hi end
  return x
end

local function now_ms()
  return millis():tofloat()
end

local function check_trigger(knob)
  local trig = P_TRIG:get()
  if trig == last_trig then return end
  last_trig = trig
  if P_AUTO:get() < 0.5 then return end
  local up = clamp(P_LIFT:get(), 800, 2200)
  if math.abs(knob - up) <= AT_LIFT_US then return end   -- the knob already holds it up
  if lift == nil then
    lift = { knob = knob, started = now_ms(), held_from = nil }
    gcs:send_text(6, "Scoop: auto lift (bottle in the scoop)")
  end
end

function update()
  local knob = rc:get_pwm(RC_CHAN)
  if knob == nil or knob < 800 or knob > 2200 then
    lift = nil
    return update, DT_MS                    -- no radio value: hold where it is
  end
  if pos == nil then
    pos = knob                              -- first value: start there
  end
  check_trigger(knob)

  local target = knob
  if lift ~= nil then
    local t = now_ms()
    if math.abs(knob - lift.knob) > KNOB_MOVED_US then
      lift = nil                            -- the pilot moved the knob: the knob wins
      gcs:send_text(6, "Scoop: auto lift ended by the CH5 knob")
    elseif t - lift.started > MAX_LIFT_MS then
      lift = nil
    else
      local up = clamp(P_LIFT:get(), 800, 2200)
      if lift.held_from == nil and math.abs(pos - up) < 2 then
        lift.held_from = t                  -- reached the top: start holding
      end
      if lift.held_from ~= nil and t - lift.held_from >= clamp(P_HOLD:get(), 0.3, 10) * 1000 then
        lift = nil                          -- held long enough: back to the knob
      else
        target = up
      end
    end
  end

  local dt = DT_MS / 1000.0
  local vmax = FULL_SPEED_US * clamp(P_SPEED:get(), 10, 100) / 100.0
  local soft = clamp(P_SOFT:get(), 0.0, 1.0)
  local acc = (soft > 0.01) and (vmax / soft) or 1e9
  local err = target - pos
  -- fastest speed that can still stop exactly on the target, capped at vmax
  local want = math.min(vmax, math.sqrt(2.0 * acc * math.abs(err)))
  if err < 0 then want = -want end
  local dv = clamp(want - vel, -acc * dt, acc * dt)
  vel = vel + dv
  local step = vel * dt
  if math.abs(step) >= math.abs(err) or math.abs(err) < 2 then
    pos = target
    vel = 0.0
  else
    pos = pos + step
  end
  SRV_Channels:set_output_pwm(OUT_FUNC, math.floor(pos + 0.5))
  return update, DT_MS
end

gcs:send_text(6, "Scoop: smooth CH5, speed " .. tostring(P_SPEED:get()) .. " %, auto lift " ..
  ((P_AUTO:get() >= 0.5) and "on" or "off"))
return update, DT_MS
