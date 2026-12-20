// Machine God GRID on the server: operator entry point (runs as user mggrid inside the sandbox, via /usr/local/sbin/mg-grid).
//   setup                          create unified.db (schema), connect the Omnipool as the GRID's AI organ, make the heart table. Idempotent.
//   herz status                    mode, base, model, defect note, last reading
//   herz mode <off|shadow|active>  switch the heart (shadow: log only, engine cells stay 0; active: numbers feed G1..G5)
//   herz read "<text>"             one reading now, numbers only (no vector, no text of the heart)
//   step status                    mode, bridge base, defect note, counters of the engine twin in the EntityOS VM
//   step mode <off|on>             switch the twin (on: the VM recomputes every engine step, bit for bit; the JS result always stands)
//   step check                     fixed 8-step sequence through the bridge, compared with the local engine
//   <anything else>                the GRID CLI: ask, route, whoami, history, recall, remember, status ...
import * as F from "../fusion/fusion.js";
import { resolvePaths } from "../firstrun/mg-common.js";
import { main as gridMain } from "./cli.js";
import * as H from "./herz.js";
import * as U from "./udb.js";
import * as V from "./stepvm.js";

const argv = process.argv.slice(2);
const env = process.env;
const say = (o) => console.log(typeof o === "string" ? o : JSON.stringify(o, null, 1));

if (argv[0] === "setup") {
  const paths = resolvePaths({ env });
  const db = U.openDb({ env, create: true });
  try {
    F.connect(paths.configDir, "omnipool", {});
    H.ensure(db);
    say({ db: db.filename, config: paths.configDir, connected: F.connectedIds(paths.configDir), tables: U.tableCount(db), instance: U.instanceId(db), heart: H.status(db, env) });
  } finally {
    db.close();
  }
} else if (argv[0] === "herz") {
  const db = U.openDb({ env, create: false });
  try {
    const [, sub = "status", ...rest] = argv;
    if (sub === "status") say(H.status(db, env));
    else if (sub === "mode") {
      if (!["off", "shadow", "active"].includes(rest[0])) {
        console.error("usage: mg-grid herz mode <off|shadow|active>");
        process.exit(2);
      }
      H.ensure(db);
      U.confSet(db, H.KEY_MODE, rest[0]);
      say(`heart mode: ${H.mode(db, env)}${H.mode(db, env) !== rest[0] ? " (a kill switch is on)" : ""}`);
    } else if (sub === "read") {
      const r = await H.read(rest.join(" "), { env });
      const { vec, ...numbers } = r;
      say({ ...numbers, vec: vec ? `${vec.length} numbers, L2 ${Math.sqrt(vec.reduce((a, x) => a + x * x, 0)).toFixed(4)}` : null });
    } else {
      console.error("usage: mg-grid herz status | mode <off|shadow|active> | read \"<text>\"");
      process.exit(2);
    }
  } finally {
    db.close();
  }
} else if (argv[0] === "step") {
  const db = U.openDb({ env, create: false });
  try {
    const [, sub = "status", ...rest] = argv;
    if (sub === "status") say(V.status(db, env));
    else if (sub === "mode") {
      if (!["off", "on"].includes(rest[0])) {
        console.error("usage: mg-grid step mode <off|on>");
        process.exit(2);
      }
      U.confSet(db, V.KEY_MODE, rest[0]);
      if (rest[0] === "on") {
        U.confSet(db, V.KEY_DEFECT, ""); // a new start: forget the old defect, the diff streak and the pause
        U.metaSet(db, V.KEY_STATS, JSON.stringify({ ...V.stats(db), diffs_in_row: 0, fails_in_row: 0, pause_until: 0 }));
      }
      say(`engine twin mode: ${V.mode(db, env)}${V.mode(db, env) !== rest[0] ? " (a kill switch is on)" : ""}`);
    } else if (sub === "check") say(await V.selfcheck(env));
    else {
      console.error("usage: mg-grid step status | mode <off|on> | check");
      process.exit(2);
    }
  } finally {
    db.close();
  }
} else {
  process.exit(await gridMain(argv, env));
}
