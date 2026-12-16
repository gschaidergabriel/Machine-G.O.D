"""dynamik_mlp.py -- NeRD-artiges Dynamikmodell des Kopfes (verkleinert): MLP (Befehl, Stellung) -> Bildverschiebung. Vergleich gegen das lineare Vorwaertsmodell per 5-fach-Kreuzvalidierung.
Aufruf: python3 dynamik_mlp.py <babbeln.json>"""
import json
import sys

import numpy as np

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import motorik as M


def daten(schritte):
    X, Y = [], []
    for d in schritte:
        pre = [(t, ex, ey) for t, ex, ey in d["serie"] if t < -0.2]
        spaet = [(t, ex, ey) for t, ex, ey in d["serie"] if 1.5 <= t <= 3.4]
        if not pre or not spaet:
            continue
        e0 = np.array([np.median([p[1] for p in pre]), np.median([p[2] for p in pre])])
        e1 = np.array([np.median([p[1] for p in spaet]), np.median([p[2] for p in spaet])])
        X.append([d["dp"], d["dt"], d["pos_vorher"][0], d["pos_vorher"][1]])
        Y.append(e1 - e0)
    return np.array(X, float), np.array(Y, float)


def mlp_fit(X, Y, ep=1500, h=8, seed=0, lr=0.02):
    r = np.random.RandomState(seed)
    xs = np.array([10, 10, 30, 30.0])
    W = [r.randn(4, h) * 0.3, np.zeros(h), r.randn(h, 2) * 0.3, np.zeros(2)]
    # lineare Skip-Verbindung: Ausgabe = A x + MLP(x) (so lernt das Netz nur die Abweichung vom linearen Modell)
    A = np.zeros((4, 2))
    ps = [A] + W
    m = [np.zeros_like(p) for p in ps]
    v = [np.zeros_like(p) for p in ps]
    Xn = X / xs
    for t in range(1, ep + 1):
        h1 = np.tanh(Xn @ W[0] + W[1])
        o = Xn @ A + h1 @ W[2] + W[3]
        do = 2 * (o - Y) / len(X)
        gA = Xn.T @ do
        g2 = h1.T @ do
        g3 = do.sum(0)
        dh = (do @ W[2].T) * (1 - h1 ** 2)
        g0 = Xn.T @ dh
        g1 = dh.sum(0)
        gr = [gA, g0, g1, g2, g3]
        for i, (p, g) in enumerate(zip(ps, gr)):
            m[i] = 0.9 * m[i] + 0.1 * g
            v[i] = 0.999 * v[i] + 0.001 * g ** 2
            p -= lr * (m[i] / (1 - 0.9 ** t)) / (np.sqrt(v[i] / (1 - 0.999 ** t)) + 1e-8)
    return lambda x: (x / xs) @ A + np.tanh((x / xs) @ W[0] + W[1]) @ W[2] + W[3]


def main(p):
    X, Y = daten(json.load(open(p))["schritte"])
    n = len(X)
    idx = np.random.RandomState(1).permutation(n)
    fold = np.array_split(idx, 5)
    e_lin, e_mlp = [], []
    for k in range(5):
        te = fold[k]
        tr = np.concatenate([fold[j] for j in range(5) if j != k])
        A = np.c_[X[tr][:, :2], np.ones(len(tr))]
        c = np.linalg.lstsq(A, Y[tr], rcond=None)[0]
        e_lin.append(((np.c_[X[te][:, :2], np.ones(len(te))] @ c - Y[te]) ** 2).ravel())
        f = mlp_fit(X[tr], Y[tr])
        e_mlp.append(((f(X[te]) - Y[te]) ** 2).ravel())
    print(json.dumps({"n": n, "rmse_linear_grad": round(float(np.sqrt(np.concatenate(e_lin).mean())), 3), "rmse_mlp_grad": round(float(np.sqrt(np.concatenate(e_mlp).mean())), 3),
                      "hinweis": "Kreuzvalidierung 5-fach; MLP = lineare Skip-Verbindung + 8 tanh"}))


if __name__ == "__main__":
    main(sys.argv[1])
