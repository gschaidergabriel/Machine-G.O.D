# mg-fasgwt: the second GWT (FAS x EEA), SHADOW

`fas/` is the FAS x EEA Integration Kit v0.3 package, byte-identical (checked with diff). `server.py` is the only new Python file: a single-threaded
loopback seam (127.0.0.1:8482) around `fas.workspace.Workspace` and `fas.host_port.HostPort`. The JS side is `grid/fasgwt.js`.

## What runs
- Two workspaces with different mechanics. The GRID engine (salience cells vs a slow baseline) is untouched. The FAS Workspace (leaky integrator, analytical
  ignition at `on=0.6`, selection by field probability x verified state change, broadcast, uptake, reentry, independent halt) runs next to it.
- Coupling is ONE direction and SHADOW only: GRID frame (winner cell, abstain, max_score, thresh, step; numbers, never prompt text) -> `/observe`.
  Broadcasts -> `/pending` -> `mg_fasgwt_log` (durable) -> `/ack`. Nothing flows back into the engine. Authority `none`. There is no active mode.
- Default OFF. Switch on: `star_config mg.fasgwt.mode=shadow`. Off again: mode `off`, or `MG_FASGWT_OFF=1`, or `mg.fasgwt.kill=1`.
- Sidecar DB `~/.local/share/machine-god/fas-gwt.sqlite` (own file, no migration of any existing DB). Log tables `mg_fasgwt_obs`, `mg_fasgwt_log` in the GRID DB.

## Known limits (measured or stated by the kit, not hidden)
- The FAS interpreter state is `demo_state()`, i.e. synthetic. The mapping GRID frame -> concept (`CELL_CONCEPT` in server.py) is an illustrative design choice, untuned.
- A broadcast ignites ~3 s after a strong observation (tau 3 s), so it is delivered with a LATER turn. A repeated low-drive event resets the drive; repeated identical frames never ignite.
- Delivery is at-least-once; the host dedups by `event_id` (UNIQUE) and ACKs only after the row is stored.
- No emergence is claimed. Required before any coupling back or any claim: the 4-condition comparison at equal budget (GRID alone, FAS-GWT alone, coupled,
  coupled with shuffled time series), preregistered, on shadow data from `mg_fasgwt_obs/log`. Failed hypotheses are results.

## Run / stop (manual, not installed as a unit)
    MG_FASGWT_PORT=8482 python3 organs/fas-gwt/server.py
Rollback: set mode off, stop the process, delete `organs/fas-gwt`, `grid/fasgwt*.js`, and the three `mg-patch W1*` lines in `grid/core.js` (backup of core.js before the patch: see the 0.1.2 dir).
