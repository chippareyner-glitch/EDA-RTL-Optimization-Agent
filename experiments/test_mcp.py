"""Offline checks for the experimental controller, no provider or synthesis calls."""
import unittest

from experiments.mcp_search import fixed, parse_actions, prompt
from experiments.menu import first_pair, menu_prompt, options, prior_pair, select_pair


class PolicyTest(unittest.TestCase):
    def setUp(self):
        self.info = dict(cells={"$add": 1}, top="private_name", gold=dict(area=42, delay_ps=99),
                         recipes=["rewrite", "xsafe-gates-bal"], hints=[], source=["rewrite"])
        self.history = [dict(parent="gold", recipe="rewrite", id="c1", status="unverified"),
                        dict(parent="c1", recipe="xsafe-simple-gates", status="failed",
                             error="private_path")]

    def test_input_shape(self):
        self.assertEqual(parse_actions('[["gold","x"],["prev","y"]]')[1], ["prev", "y"])
        for raw in ('null', '[]', '[["gold","x"],{}]', '[["gold",1],["prev","x"]]'):
            with self.assertRaises(ValueError):
                parse_actions(raw)

    def test_no_names_or_diagnostics(self):
        choices = options(self.info, self.history)
        for message in (prompt(self.info, self.history), menu_prompt(self.info, self.history, choices)):
            self.assertNotIn("private_", message)

    def test_menu_bounds(self):
        opts = options(self.info, self.history)
        self.assertEqual(select_pair("0", opts), opts[0])
        for value in ("-1", str(len(opts)), "abc"):
            with self.assertRaises(ValueError):
                select_pair(value, opts)

    def test_seed_failure_falls_back_to_gold(self):
        self.history[0].pop("id")
        for pair in options(self.info, self.history) + [fixed(self.info, 1, self.history)]:
            self.assertEqual(pair[0][0], "gold")

    def test_selection_depends_on_structure(self):
        self.assertEqual(prior_pair(self.info, 1, self.history)[0], ["c1", "brent-kung-arith"])
        self.info.update(hints=["cmp_sub_chain"], source=[])
        self.assertEqual(first_pair(self.info), [["gold", "sklansky-level-opt"], ["prev", "xsafe-gates-bal"]])
