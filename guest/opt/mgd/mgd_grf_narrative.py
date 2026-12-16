"""GRF part 3, narrative_organ: a compressed story S(t) about z_self that must predict z_self(t+1) (self-consistency). The story is HELD fixed
between misses: z_hat(t+1) = z_self(t) + slope(S) is committed before z_self(t+1) is seen; a miss (loss > running mean + 2 sd, >= 8 samples)
re-derives S from the recent window and counts a narrative update. Story = per-dim trend (-1/0/+1, dead band 0.05), slope, dominant dim,
regime (steady / drifting / turbulent by mean |dz|). Functional summary only, no inner-life wording. Stdlib only. Spec: docs/GRF_SELF_MODEL.md."""
import math

DEAD_BAND = 0.05
WINDOW = 6
MIN_SAMPLES = 8


def derive(hist):
    k = len(hist[-1])
    n = len(hist)
    if n < 2:
        slope = [0.0] * k
    else:  # least-squares slope per dim over the window
        xs = list(range(n))
        mx = sum(xs) / n
        den = sum((x - mx) ** 2 for x in xs)
        slope = []
        for j in range(k):
            ys = [h[j] for h in hist]
            my = sum(ys) / n
            slope.append(sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den)
    trend = [0 if abs(s) < DEAD_BAND else (1 if s > 0 else -1) for s in slope]
    dz = [sum(abs(b[j] - a[j]) for j in range(k)) / k for a, b in zip(hist, hist[1:])]
    mdz = sum(dz) / len(dz) if dz else 0.0
    regime = "steady" if mdz < 0.05 else "drifting" if mdz < 0.3 else "turbulent"
    dom = max(range(k), key=lambda j: abs(slope[j]))
    return {"trend": trend, "slope": [round(s, 6) for s in slope], "dominant": dom, "regime": regime}


def text_of(S):
    words = {1: "rising", -1: "falling"}
    moving = ["z%d %s" % (j + 1, words[t]) for j, t in enumerate(S["trend"]) if t]
    return "regime %s; %s" % (S["regime"], ", ".join(moving) if moving else "no clear trend")


class Narrative:
    def __init__(self, k=4):
        self.k = k
        self.hist, self.S, self.z_hat = [], None, None
        self.n, self.mean, self.m2, self.updates, self.text = 0, 0.0, 0.0, 0, ""

    def step(self, z_self):
        z = [float(v) for v in z_self]
        loss, miss = None, False
        if self.z_hat is not None:
            loss = sum((a - b) ** 2 for a, b in zip(self.z_hat, z)) / self.k
            if self.n >= MIN_SAMPLES:
                sd = math.sqrt(self.m2 / (self.n - 1)) if self.n > 1 else 0.0
                miss = loss > self.mean + 2.0 * sd
            self.n += 1
            d = loss - self.mean
            self.mean += d / self.n
            self.m2 += d * (loss - self.mean)
        self.hist = (self.hist + [z])[-WINDOW:]
        if self.S is None or miss or len(self.hist) < WINDOW:  # the story forms over the first window, then is held until a miss
            self.S = derive(self.hist)
            self.text = text_of(self.S)
            if miss:
                self.updates += 1
        self.z_hat = [a + s for a, s in zip(z, self.S["slope"])]
        return {"S": self.S, "consistency_loss": round(loss or 0.0, 6), "miss": miss, "updates": self.updates, "text": self.text,
                "regime": self.S["regime"], "z_hat_next": [round(v, 6) for v in self.z_hat]}

    def snapshot(self):
        return {k: getattr(self, k) for k in ("k", "hist", "S", "z_hat", "n", "mean", "m2", "updates", "text")}

    def restore(self, d):
        for k, v in d.items():
            setattr(self, k, v)
