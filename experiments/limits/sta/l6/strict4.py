"""Exploit the strict-comparison carry as a lower bound on the subtract carry."""

from random import Random
from div_low import build as stages

CASE = 4


def build(w, cut, lo, hi, ph, gate, ctrl, pol):
    v = stages(w, 0, 0, 0)
    # g implies p, so either majority form implements the carry.
    prop = [
        "(x[i] ^ B[i]) ? x[i] : d[i]",
        "(x[i] ^ B[i]) ? bn[i] : d[i]",
        "g[i] | (p[i] & d[i])",
        "p[i] & (g[i] | d[i])",
        "(x[i] & d[i]) | ((x[i] | d[i]) & bn[i])",
    ][lo]
    high = [
        "g[i] | (p[i] & high[i])",
        "p[i] & (g[i] | high[i])",
        "bn[i] ? (x[i] | high[i]) : (x[i] & high[i])",
        "(x[i] ^ B[i]) ? bn[i] : high[i]",
    ][hi]
    v = v.replace("(x[i] ^ B[i]) ? x[i] : d[i]", prop).replace("g[i] | (p[i] & high[i])", high)
    if cut:
        # With initial carry one, a low prefix generates iff X >= B.
        # With initial carry zero the same prefix generates iff X > B.
        # A prefix without a kill propagates the extra one.
        include = [
            "d[i+1] | (&p[i:0])",
            "d[i+1] | (~|(x[i:0] ^ B[i:0]))",
            "p[i] & (g[i] | c[i])",
            "g[i] | (p[i] & c[i])",
        ][ctrl]
        v = v.replace(
            "delta[i] ? x[i] : bn[i]", f"i < {cut} ? ({include}) : (delta[i] ? x[i] : bn[i])"
        )
    if ph:
        v = v.replace(f"&p[7:{w}]", f"~|(x[7:{w}] ^ B[7:{w}])")
    if gate:
        v = v.replace(
            "gh | (ph & low)", ["", "(gh | ph) & (gh | low)", "(ph ? (low | gh) : gh)"][gate]
        )
    if pol:
        v = v.replace("(* keep *) wire take =", "(* keep *) wire skip = ~(")
        v = v.replace(";\n        assign q[", ");\n        wire take = ~skip;\n        assign q[")
    return v


def generate():
    rng = Random(640)
    for _ in range(208):
        k = tuple(
            rng.choice(q)
            for q in (
                [4, 5, 5, 5, 6],
                [0, 0, 1, 2, 3, 4, 5],
                [0, 0, 0, 1, 2, 3, 4],
                [0, 0, 1, 1, 2, 3],
                [0, 0, 0, 1],
                [0, 0, 1, 2],
                range(4),
                range(2),
            )
        )
        yield k, build(*k)
