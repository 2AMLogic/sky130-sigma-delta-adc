"""Tests for the Router methods #201, #404, #400 and #445 unified into
layout/analog/layout_common.py: `connect_met1` (one shared body, per-class
`COL_BUDGET`, docstring and richer exhaust message in the single copy), the
net-aware `add_shape` (the base bookkeeping the integrator's
`summing_node_report()` reads), `finish_trunks` (one shared body that skips
zero-height trunks -- measured in #201 to be unreachable in the OTA cell and
to fire once, on an OTA escape's column, in the integrator), the three
hoisted out of the generators: `add_met1`/`add_met` (#404) and the column
proposal `columns` (#400), the MiM riser `connect_cap` (#445: the
candidate search, reservation and ordered via stack shared, each cell
keeping its escape and clearance rule as the two hooks it reads), and the
keyword-only `pinned_col` both connectors take (#487: the one candidate a
caller chooses, in place of replacing the router's `columns` proposal for
the call). Run:
python3 -I -m unittest discover -s layout/analog -p 'test_*.py'

No klt, no PDK, no EDA tool, no network, no fixtures: pure geometry over the
shared `Router`, exactly like test_router_core.py. The bookkeeping tests
drive a bare `Router` (the base policies), and the budget tests subclasses
that set only `COL_BUDGET`. The two rules the cells differ in -- the OTA
proposes the full pitch range of columns and books none of its helper metal
into `by_net`; the integrator clips the proposal at its routing boundary and
books everything (operator ruling on #400, option `preserve`) -- are pinned
on the production Router classes themselves, loaded from the generators, so
a future divergence has to come back through the shared body or break these
pins.
"""
import unittest

from layout_common import (Anchor, BUCKET_NM, L_MET1, L_MET2, L_MET3, L_MET4,
                           L_VIA, L_VIA2, L_VIA3, MET34_W_UM, PAD34_UM,
                           Rect, RouteError, Router, VIA2_UM, VIA3_UM, VIA_UM,
                           WIRE_UM, nm)
from layout_test_common import load_generator


OTA_FD = load_generator("ota_fd/gen_ota_fd.py")
INTEGRATOR = load_generator("integrator/gen_integrator.py")

#: (generator, its Router, `COL_BUDGET`, books helper metal into `by_net`,
#: clips `columns` at the routing boundary): the per-cell rules #400 kept.
CELLS = (("gen_ota_fd", OTA_FD.Router, 24, False, False),
         ("gen_integrator", INTEGRATOR.Router, 48, True, True))


class Budget24(Router):
    COL_BUDGET = 24


class Budget48(Router):
    COL_BUDGET = 48


def wide_anchor(y=3.0):
    # Spanning the whole search window: every candidate column is inside the
    # strap, so the shared search takes the first free one with no met1 jog.
    return Anchor("n", "blk", "met1", y, 1.0, 39.0, (), jog_um=0.0)


def cap3_up():
    # A met3 MiM terminal at (5, 6) on a block spanning y 2..8, facing up.
    return Anchor("cc", "ccm", "cap3", 6.0, 5.0, 5.0, ["A"], port_dir=90,
                  block_y0=2.0, block_y1=8.0)


def cap4_down():
    # A met4 MiM terminal at (5, 4) on the same block, facing down.
    return Anchor("cc", "ccm", "cap4", 4.0, 5.0, 5.0, ["A"], port_dir=270,
                  block_y0=2.0, block_y1=8.0)


#: The MiM riser rules each cell kept through #445: the y the run drops to
#: for `cap3_up` / `cap4_down` (the OTA's edge is fixed by the plane, the
#: integrator's follows the port), and whether a cap4 landing pad is
#: checked on met4.
DROP_Y = {"gen_ota_fd": (0.8, 9.2), "gen_integrator": (9.2, 0.8)}
PAD_ON_MET4 = {"gen_ota_fd": False, "gen_integrator": True}


class SharedBodyTests(unittest.TestCase):
    """The shared methods are defined once, on the base, and no per-budget
    subclass carries its own copy."""

    def test_methods_live_on_the_base(self):
        for name in ("connect_met1", "connect_cap", "cap_escape_y",
                     "cap_free", "finish_trunks", "add_shape",
                     "add_met1", "add_met", "columns"):
            self.assertIn(name, Router.__dict__, name)

    def test_budget_subclasses_share_one_connect_met1(self):
        self.assertIs(Budget24.connect_met1, Budget48.connect_met1)

    def test_shared_docstring_survived_the_unification(self):
        self.assertIn("met2 trunk", Router.connect_met1.__doc__)

    def test_bare_router_carries_the_mechanics_and_no_riser_rule(self):
        # #445: the base holds the riser's search, reservation and stack and
        # no policy of its own -- with no cell to say where the run leaves
        # the block, it refuses rather than guess.
        a = Anchor("cc", "ccm", "cap3", 6.0, 5.0, 5.0, ["A"], port_dir=90,
                   block_y0=2.0, block_y1=8.0)
        with self.assertRaises(NotImplementedError):
            Router(0.0, 20.0, 0.0, 20.0).connect_cap(a)


class AddShapeTaggingTests(unittest.TestCase):
    """The base add_shape books a net-tagged copy into `by_net` only when a
    net is named; the shared finish_trunks always names one, and the helpers
    add_met1/add_met do where `TAG_METAL_BY_NET` is set (AddMetTests, the
    base's rule -- CellPolicyTests pins the OTA's omission on its own
    Router), as does the shared riser on its met2 landing pad (RiserPadTests,
    the integrator-only tag).  So what stays untagged is a cut (mcon, the
    via drops) or metal a cell's own connect_* method draws without one."""

    def test_untagged_shape_enters_shapes_only(self):
        r = Router(0.0, 10.0, 0.0, 10.0)
        rect = Rect.centred(5.0, 5.0, 0.5, 0.2)
        r.add_shape(L_MET2, rect)
        self.assertEqual(r.shapes, [(L_MET2, rect)])
        self.assertEqual(dict(r.by_net), {})

    def test_tagged_shape_enters_both(self):
        r = Router(0.0, 10.0, 0.0, 10.0)
        rect = Rect.centred(5.0, 5.0, 0.5, 0.2)
        r.add_shape(L_MET2, rect, "n")
        self.assertEqual(r.shapes, [(L_MET2, rect)])
        self.assertEqual(r.by_net[("n", L_MET2)], [rect])

    def test_same_net_and_layer_accumulates(self):
        r = Router(0.0, 10.0, 0.0, 10.0)
        a = Rect.centred(2.0, 5.0, 0.5, 0.2)
        b = Rect.centred(8.0, 5.0, 0.5, 0.2)
        r.add_shape(L_MET2, a, "n")
        r.add_shape(L_MET2, b, "n")
        self.assertEqual(r.by_net[("n", L_MET2)], [a, b])


class AddMetTests(unittest.TestCase):
    """The met1 / met3-met4 bookkeeping #404 hoisted out of the two
    generators: one body.  The base books every rectangle into `by_net`
    (`TAG_METAL_BY_NET`, the integrator's rule; CellPolicyTests pins the
    OTA's omission on its own Router).  The wire lengths here are what
    `finalize_routing` rounds into the route summary, so each method's rule
    is pinned on its own."""

    def setUp(self):
        self.r = Router(0.0, 10.0, 0.0, 10.0)

    def test_add_met1_books_shape_net_and_long_side_wire(self):
        run = Rect(1000, 1830, 5000, 2170)        # 4.0um by 0.34um
        self.r.add_met1("n", [run])
        self.assertEqual(self.r.shapes, [(L_MET1, run)])
        self.assertEqual(self.r.by_net[("n", L_MET1)], [run])
        self.assertEqual(self.r.met1_index[0], [("n", run)])
        self.assertAlmostEqual(self.r.wire_um["n"], 4.0, places=9)

    def test_add_met1_wire_length_is_the_long_side_per_rect(self):
        # A square and a tall run: max(dx, dy) per rect, summed per net --
        # never dx + dy, which is add_met's rule.
        square = Rect(5000, 5000, 5340, 5340)
        tall = Rect(4830, 1000, 5170, 3000)
        self.r.add_met1("n", [square, tall])
        self.assertAlmostEqual(self.r.wire_um["n"], 0.34 + 2.0, places=9)
        self.r.add_met1("n", [square])
        self.assertAlmostEqual(self.r.wire_um["n"], 0.68 + 2.0, places=9)
        self.assertNotIn("m", self.r.wire_um)

    def test_add_met1_indexes_every_bucket_a_rect_spans(self):
        # 1900..2100nm straddles the 2000nm bucket edge, so buckets 0 and 1
        # both hold the rect; a run at -3900..-3700nm floors into bucket -2
        # (a truncating division would misfile it under -1) and no other.
        cross = Rect(0, 1900, 1000, 2100)
        below = Rect(0, -3900, 1000, -3700)
        self.r.add_met1("n", [cross, below])
        self.assertEqual(self.r.met1_index[0], [("n", cross)])
        self.assertEqual(self.r.met1_index[1], [("n", cross)])
        self.assertEqual(self.r.met1_index[-2], [("n", below)])
        self.assertEqual(sorted(self.r.met1_index), [-2, 0, 1])
        # met1_free reads the negative bucket: another net's run touching
        # the one below is rejected, one exactly a clearance away is free.
        self.assertFalse(self.r.met1_free("m", [Rect(0, -3700, 1000, -3500)]))
        self.assertTrue(self.r.met1_free("m", [Rect(0, -3560, 1000, -3500)]))

    def test_add_met_appends_to_the_callers_store_and_names_the_net(self):
        store: list = []
        riser = [Rect(1000, 1000, 1300, 4000), Rect(1000, 3700, 6000, 4000)]
        self.r.add_met(L_MET3, store, "n", riser)
        self.assertEqual(store, [("n", riser[0]), ("n", riser[1])])
        self.assertEqual(self.r.shapes,
                         [(L_MET3, riser[0]), (L_MET3, riser[1])])
        self.assertEqual(self.r.by_net[("n", L_MET3)], riser)
        self.assertEqual(self.r.met3, [])
        self.assertEqual(dict(self.r.met1_index), {})

    def test_add_met_wire_length_is_dx_plus_dy_per_rect(self):
        # The L-shaped riser's two runs, (0.3 + 3.0) and (5.0 + 0.3): the
        # sum per rect, where add_met1 books the long side only.
        riser = [Rect(1000, 1000, 1300, 4000), Rect(1000, 3700, 6000, 4000)]
        self.r.add_met(L_MET4, self.r.met4, "n", riser)
        self.assertEqual([net for net, _rect in self.r.met4], ["n", "n"])
        self.assertAlmostEqual(self.r.wire_um["n"], 3.3 + 5.3, places=9)
        self.assertEqual(sorted(self.r.by_net), [("n", L_MET4)])


class CellPolicyTests(unittest.TestCase):
    """The two per-cell rules #400 preserved, read off the production Router
    classes: both inherit the one shared body of each helper and state
    their rule as a class-level policy instead of an override."""

    def test_cells_inherit_the_shared_bodies(self):
        for name, cell, _budget, _tag, _clip in CELLS:
            with self.subTest(generator=name):
                for method in ("columns", "add_met1", "add_met",
                               "connect_cap"):
                    self.assertIs(getattr(cell, method), getattr(Router, method))

    def test_cells_state_both_riser_rules_as_overrides(self):
        # #445 kept each cell's escape and clearance rule: both hooks are
        # the cell's own, so neither Router can fall back to the base's
        # refusal, and neither inherits the other cell's rule.
        for name, cell, _budget, _tag, _clip in CELLS:
            with self.subTest(generator=name):
                for hook in ("cap_escape_y", "cap_free"):
                    self.assertIn(hook, cell.__dict__, hook)
                    self.assertIsNot(getattr(cell, hook), getattr(Router, hook))
        self.assertIsNot(OTA_FD.Router.cap_free, INTEGRATOR.Router.cap_free)
        self.assertIsNot(OTA_FD.Router.cap_escape_y,
                         INTEGRATOR.Router.cap_escape_y)

    def test_cells_state_their_policies_and_budgets(self):
        for name, cell, budget, tag, clip in CELLS:
            with self.subTest(generator=name):
                self.assertIs(cell.TAG_METAL_BY_NET, tag)
                self.assertIs(cell.CLIP_COLUMNS, clip)
                self.assertEqual(cell.COL_BUDGET, budget)

    def test_add_met1_books_by_net_on_the_integrator_only(self):
        run = Rect(1000, 1830, 5000, 2170)        # 4.0um by 0.34um
        for name, cell, _budget, tag, _clip in CELLS:
            with self.subTest(generator=name):
                r = cell(0.0, 10.0, 0.0, 10.0)
                r.add_met1("n", [run])
                # Emission, the met1 index and the wire length are the same
                # bookkeeping in both cells ...
                self.assertEqual(r.shapes, [(L_MET1, run)])
                self.assertEqual(r.met1_index[0], [("n", run)])
                self.assertAlmostEqual(r.wire_um["n"], 4.0, places=9)
                # ... only the by_net entry is the OTA's omission.
                self.assertEqual(dict(r.by_net),
                                 {("n", L_MET1): [run]} if tag else {})

    def test_add_met_books_by_net_on_the_integrator_only(self):
        riser = [Rect(1000, 1000, 1300, 4000), Rect(1000, 3700, 6000, 4000)]
        for name, cell, _budget, tag, _clip in CELLS:
            with self.subTest(generator=name):
                r = cell(0.0, 10.0, 0.0, 10.0)
                r.add_met(L_MET3, r.met3, "n", riser)
                r.add_met(L_MET4, r.met4, "n", riser)
                self.assertEqual(r.shapes,
                                 [(L_MET3, rect) for rect in riser]
                                 + [(L_MET4, rect) for rect in riser])
                self.assertEqual(r.met3, [("n", rect) for rect in riser])
                self.assertEqual(r.met4, [("n", rect) for rect in riser])
                self.assertAlmostEqual(r.wire_um["n"], 2 * (3.3 + 5.3),
                                       places=9)
                self.assertEqual(dict(r.by_net),
                                 {("n", L_MET3): riser, ("n", L_MET4): riser}
                                 if tag else {})

    def test_met2_trunks_are_tagged_in_both_cells(self):
        # finish_trunks names the net to add_shape itself; the policy governs
        # only the two helpers, so the OTA's one by_net entry is its trunks.
        trunk = Rect.vwire(10.0, 2.0, 8.0, WIRE_UM)
        for name, cell, _budget, _tag, _clip in CELLS:
            with self.subTest(generator=name):
                r = cell(0.0, 50.0, 0.0, 50.0)
                r.trunk_y[("vout", 10.0)].extend([2.0, 8.0])
                r.finish_trunks()
                self.assertEqual([(layer, rect.as_um()) for layer, rect in r.shapes],
                                 [(L_MET2, trunk.as_um())])
                self.assertEqual([rect.as_um() for rect in r.by_net[("vout", L_MET2)]],
                                 [trunk.as_um()])


class CellColumnsPolicyTests(unittest.TestCase):
    """`columns` on the production classes.  The sweep runs one pitch at a
    time from the floor below the routing window's 2.0um margin to the
    ceiling above it; in-anchor columns come first, then distance from pref
    with the lower column first on a tie, and reserved columns never
    appear.  The OTA keeps every pitch the sweep reaches; the integrator
    keeps only those inside the margin, bounds inclusive."""

    #: x_lo 2.2 / x_hi 4.2 puts the margin at 0.2..6.2, between pitches, so
    #: the sweep's 0.0 and 6.5 lie outside it: the OTA's alone.
    BY_DISTANCE = [2.0, 4.0, 1.5, 4.5, 1.0, 5.0, 0.5, 5.5]

    def test_boundary_window_ota_keeps_the_overshoot_integrator_clips(self):
        for name, cell, _budget, _tag, clip in CELLS:
            with self.subTest(generator=name):
                r = cell(2.2, 4.2, 0.0, 1.0)
                r.reserve_column(3.0)
                self.assertEqual(r.columns(2.5, 3.5, 3.0),
                                 [2.5, 3.5] + self.BY_DISTANCE
                                 + ([6.0] if clip else [0.0, 6.0, 6.5]))

    def test_clip_bounds_are_inclusive_at_a_pitch_aligned_margin(self):
        # x_lo 2.0 / x_hi 4.0 puts the margin exactly at 0.0..6.0, both on
        # the pitch: the integrator keeps both ends, and only the sweep's
        # 6.5 goes.
        for name, cell, _budget, _tag, clip in CELLS:
            with self.subTest(generator=name):
                r = cell(2.0, 4.0, 0.0, 1.0)
                self.assertEqual(r.columns(3.0, 3.0, 3.0),
                                 [3.0, 2.5, 3.5] + self.BY_DISTANCE
                                 + [0.0, 6.0] + ([] if clip else [6.5]))


class RiserPadTests(unittest.TestCase):
    """`connect_cap`, the shared MiM riser (#445), on both production
    Routers: the same ordered stack on either plane -- the run and its wire
    on the riser's plane, one landing pad on met3, the via3 only on the met4
    plane, then via2 and the met2 pad -- with the column and both neighbours
    reserved and the trunk endpoint booked.  The cells differ in where the
    run leaves the block (cap3 facing up and cap4 facing down come out on
    opposite edges) and in the met2 pad's `by_net` tag, the integrator's
    alone (`TAG_METAL_BY_NET`)."""

    def shapes_um(self, r):
        return [(layer, rect.as_um()) for layer, rect in r.shapes]

    def store_um(self, store):
        return [(net, rect.as_um()) for net, rect in store]

    def booked_um(self, r):
        return {(net, layer): [rect.as_um() for rect in rects]
                for (net, layer), rects in r.by_net.items()}

    def test_cap3_facing_up_draws_one_met3_pad_and_no_via3(self):
        # Port facing up: the run starts 0.3um left of the anchor and takes
        # the nearest free column, 0.2um further left.  The OTA's fixed edge
        # sends it out the bottom of the block; the integrator follows the
        # port out the top.
        for name, cell, _budget, tag, _clip in CELLS:
            with self.subTest(generator=name):
                y = DROP_Y[name][0]
                r = cell(0.0, 20.0, 0.0, 20.0)
                self.assertEqual(r.connect_cap(cap3_up()), (4.5, y))
                vert = Rect.vwire(4.7, 6.0, y, MET34_W_UM)
                horiz = Rect.hwire(4.7, 4.5, y, MET34_W_UM)
                pad = Rect.centred(4.5, y, PAD34_UM, PAD34_UM)
                self.assertEqual(self.shapes_um(r), [
                    (L_MET3, vert.as_um()), (L_MET3, horiz.as_um()),
                    (L_MET3, pad.as_um()),
                    (L_VIA2, Rect.centred(4.5, y, VIA2_UM, VIA2_UM).as_um()),
                    (L_MET2, pad.as_um())])
                self.assertEqual(self.store_um(r.met3),
                                 [("cc", vert.as_um()), ("cc", horiz.as_um()),
                                  ("cc", pad.as_um())])
                self.assertEqual(r.used_cols, {nm(4.0), nm(4.5), nm(5.0)})
                self.assertEqual(r.trunk_y[("cc", 4.5)], [y])
                self.assertAlmostEqual(
                    r.wire_um["cc"],
                    (0.6 + abs(6.0 - y) + 0.6) + (0.2 + 0.6 + 0.6) + 1.2,
                    places=9)
                # The integrator books the three met3 rectangles and the
                # met2 pad under the net; the OTA books neither.
                self.assertEqual(self.booked_um(r), {
                    ("cc", L_MET3): [vert.as_um(), horiz.as_um(), pad.as_um()],
                    ("cc", L_MET2): [pad.as_um()]} if tag else {})

    def test_cap4_facing_down_draws_one_met3_pad_and_one_via3(self):
        # Port facing down: the run leaves on the anchor's own column, so
        # the horizontal wire is degenerate, and the stack carries a via3
        # between the met4 run and the met3 pad.  The integrator follows the
        # port out the bottom; the OTA's fixed edge sends it out the top.
        for name, cell, _budget, tag, _clip in CELLS:
            with self.subTest(generator=name):
                y = DROP_Y[name][1]
                r = cell(0.0, 20.0, 0.0, 20.0)
                self.assertEqual(r.connect_cap(cap4_down()), (5.0, y))
                vert = Rect.vwire(5.0, 4.0, y, MET34_W_UM)
                horiz = Rect.hwire(5.0, 5.0, y, MET34_W_UM)
                pad = Rect.centred(5.0, y, PAD34_UM, PAD34_UM)
                self.assertEqual(self.shapes_um(r), [
                    (L_MET4, vert.as_um()), (L_MET4, horiz.as_um()),
                    (L_MET3, pad.as_um()),
                    (L_VIA3, Rect.centred(5.0, y, VIA3_UM, VIA3_UM).as_um()),
                    (L_VIA2, Rect.centred(5.0, y, VIA2_UM, VIA2_UM).as_um()),
                    (L_MET2, pad.as_um())])
                self.assertEqual(self.store_um(r.met4),
                                 [("cc", vert.as_um()), ("cc", horiz.as_um())])
                self.assertEqual(self.store_um(r.met3), [("cc", pad.as_um())])
                self.assertEqual(r.used_cols, {nm(4.5), nm(5.0), nm(5.5)})
                self.assertEqual(r.trunk_y[("cc", 5.0)], [y])
                self.assertAlmostEqual(
                    r.wire_um["cc"],
                    (0.6 + abs(4.0 - y) + 0.6) + 1.2 + 1.2, places=9)
                self.assertEqual(self.booked_um(r), {
                    ("cc", L_MET4): [vert.as_um(), horiz.as_um()],
                    ("cc", L_MET3): [pad.as_um()],
                    ("cc", L_MET2): [pad.as_um()]} if tag else {})


class RiserPolicyTests(unittest.TestCase):
    """The two rules each cell kept through #445, pinned on the production
    Routers with the candidate list held to one column through the
    connectors' ``pinned_col`` (#487: the production `connect_pinned`'s own
    device)."""

    BLOCK = {"block_y0": 2.0, "block_y1": 8.0}

    def assert_untouched(self, r, met3=(), met4=()):
        self.assertEqual(r.shapes, [])
        self.assertEqual(r.used_cols, set())
        self.assertEqual(r.met3, list(met3))
        self.assertEqual(r.met4, list(met4))
        self.assertEqual(dict(r.by_net), {})
        self.assertEqual(dict(r.wire_um), {})
        self.assertEqual(dict(r.trunk_y), {})

    def test_same_net_met4_near_miss_of_the_pad_divides_the_cells(self):
        # The case that kept the clearance rules apart: a cap4 run up from
        # (5, 6) whose only candidate is x = 6.5.  A same-net met4 rectangle
        # overlaps the horizontal wire -- legal, the two merge -- but ends
        # 0.2um short of the pad, inside the 0.3um clearance.  The OTA
        # checks the two wires on met4 and the pad on met3, where nothing
        # is, and takes the column; the integrator checks the pad on met4
        # too, rejects the only candidate and raises with the field as it
        # started.
        a = Anchor("cc", "ccm", "cap4", 6.0, 5.0, 5.0, ["A"], port_dir=90,
                   **self.BLOCK)
        obstacle = Rect.um(5.7, 8.9, 6.0, 9.5)
        self.assertEqual(Rect.centred(6.5, 9.2, PAD34_UM, PAD34_UM).as_um(),
                         [6.2, 8.9, 6.8, 9.5])
        for name, cell, _budget, _tag, _clip in CELLS:
            with self.subTest(generator=name):
                r = cell(0.0, 20.0, 0.0, 20.0)
                r.met4.append(("cc", obstacle))
                if not PAD_ON_MET4[name]:
                    self.assertEqual(r.connect_cap(a, pinned_col=6.5), (6.5, 9.2))
                    self.assertEqual([layer for layer, _rect in r.shapes],
                                     [L_MET4, L_MET4, L_MET3, L_VIA3, L_VIA2,
                                      L_MET2])
                    self.assertEqual(r.used_cols, {nm(6.0), nm(6.5), nm(7.0)})
                    self.assertEqual(r.trunk_y[("cc", 6.5)], [9.2])
                    continue
                with self.assertRaises(RouteError) as ctx:
                    r.connect_cap(a, pinned_col=6.5)
                self.assertEqual(str(ctx.exception),
                                 "no met4 riser for cc at ccm")
                self.assert_untouched(r, met4=[("cc", obstacle)])

    def test_cap3_checks_the_pad_on_met3_in_both_cells(self):
        # On met3 the two rules agree: all three rectangles clear met3, so
        # the same near-miss refuses the only candidate in both cells, each
        # on its own edge of the block.
        for name, cell, _budget, _tag, _clip in CELLS:
            with self.subTest(generator=name):
                obstacle = Rect.um(5.7, DROP_Y[name][0] - 0.3, 6.0,
                                   DROP_Y[name][0] + 0.3)
                r = cell(0.0, 20.0, 0.0, 20.0)
                r.met3.append(("cc", obstacle))
                with self.assertRaises(RouteError) as ctx:
                    r.connect_cap(cap3_up(), pinned_col=6.5)
                self.assertEqual(str(ctx.exception),
                                 "no met3 riser for cc at ccm")
                self.assert_untouched(r, met3=[("cc", obstacle)])

    def test_escape_edge_is_the_otas_plane_and_the_integrators_port(self):
        # The OTA sends a met3 run out the bottom and a met4 run out the top
        # whatever the port's facing.  The integrator follows a vertical
        # facing (90 up, 270 down) and, for any other, goes up only when the
        # anchor lies strictly above the block's midpoint, y = 5.0 here.
        for plane, ota_y in (("cap3", 0.8), ("cap4", 9.2)):
            for facing in (0, 90, 180, 270):
                for ay, int_y in ((6.0, 9.2), (5.0, 0.8), (4.0, 0.8)):
                    a = Anchor("cc", "ccm", plane, ay, 5.0, 5.0, ["A"],
                               port_dir=facing, **self.BLOCK)
                    with self.subTest(plane=plane, facing=facing, y=ay):
                        self.assertEqual(
                            OTA_FD.Router(0.0, 20.0, 0.0, 20.0).connect_cap(a)[1],
                            ota_y)
                        self.assertEqual(
                            INTEGRATOR.Router(0.0, 20.0, 0.0, 20.0).connect_cap(a)[1],
                            {90: 9.2, 270: 0.8}.get(facing, int_y))


class CellDispatchTests(unittest.TestCase):
    """Each cell's own entry point, kept through #445: the OTA's ``connect``
    (met1 to ``connect_met1``, cap3 to the met3 path, every other plane to
    the met4 path) and the integrator's ``connect_pinned`` (cap planes to
    ``connect_cap``, the rest to ``connect_met1``, each handed the one
    column; the router's own ``columns`` proposal is never replaced, whether
    the commit lands or raises -- #487)."""

    def assert_proposal_intact(self, r):
        """#487: nothing in the instance dict shadows ``columns``.  The old
        swap-and-restore put the saved bound method back on the *instance*,
        where it passed the ``__func__`` identity check alone."""
        self.assertNotIn("columns", r.__dict__)
        self.assertIs(r.columns.__func__, Router.columns)

    def test_ota_connect_keeps_its_three_ways(self):
        met1 = Anchor("cc", "blk", "met1", 3.0, 1.0, 9.0, ())
        r = OTA_FD.Router(0.0, 20.0, 0.0, 20.0)
        self.assertEqual(r.connect(met1), (5.0, 3.0))
        self.assertEqual([layer for layer, _rect in r.shapes], [L_VIA])
        # cap3 on the met3 path, out the bottom whatever the facing ...
        cap3 = Anchor("cc", "ccm", "cap3", 6.0, 5.0, 5.0, ["A"], port_dir=270,
                      block_y0=2.0, block_y1=8.0)
        r = OTA_FD.Router(0.0, 20.0, 0.0, 20.0)
        self.assertEqual(r.connect(cap3), (4.5, 0.8))
        self.assertEqual([layer for layer, _rect in r.shapes],
                         [L_MET3, L_MET3, L_MET3, L_VIA2, L_MET2])
        # ... and every other plane on the met4 path, out the top.
        for plane in ("cap4", "ota", "met2"):
            a = Anchor("cc", "ccm", plane, 6.0, 5.0, 5.0, ["A"], port_dir=90,
                       block_y0=2.0, block_y1=8.0)
            with self.subTest(plane=plane):
                r = OTA_FD.Router(0.0, 20.0, 0.0, 20.0)
                self.assertEqual(r.connect(a), (5.0, 9.2))
                self.assertEqual([layer for layer, _rect in r.shapes],
                                 [L_MET4, L_MET4, L_MET3, L_VIA3, L_VIA2,
                                  L_MET2])

    def test_integrator_pinned_commit_lands_or_leaves_the_field(self):
        met1 = Anchor("cc", "blk", "met1", 3.0, 1.0, 9.0, ())
        # A cap plane commits through connect_cap on exactly the pinned
        # column; any other plane through connect_met1.
        r = INTEGRATOR.Router(0.0, 20.0, 0.0, 20.0)
        self.assertEqual(r.connect_pinned(cap4_down(), 5.0), (5.0, 0.8))
        self.assertEqual([layer for layer, _rect in r.shapes],
                         [L_MET4, L_MET4, L_MET3, L_VIA3, L_VIA2, L_MET2])
        self.assertEqual(r.used_cols, {nm(4.5), nm(5.0), nm(5.5)})
        self.assert_proposal_intact(r)
        r = INTEGRATOR.Router(0.0, 20.0, 0.0, 20.0)
        self.assertEqual(r.connect_pinned(met1, 12.0), (12.0, 3.0))
        self.assertEqual([layer for layer, _rect in r.shapes], [L_MET1, L_VIA])
        self.assertEqual(r.used_cols, {nm(12.0)})
        self.assert_proposal_intact(r)
        # A commit that raises: the cell's own met4 pad rule refuses the
        # pinned column, and connect_met1 a taken one.  Nothing is
        # committed, and the proposal is never replaced either way.
        cap4_up = Anchor("cc", "ccm", "cap4", 6.0, 5.0, 5.0, ["A"],
                         port_dir=90, block_y0=2.0, block_y1=8.0)
        obstacle = Rect.um(5.7, 8.9, 6.0, 9.5)
        r = INTEGRATOR.Router(0.0, 20.0, 0.0, 20.0)
        r.met4.append(("cc", obstacle))
        with self.assertRaises(RouteError):
            r.connect_pinned(cap4_up, 6.5)
        self.assertEqual((r.shapes, r.used_cols, r.met4),
                         ([], set(), [("cc", obstacle)]))
        self.assert_proposal_intact(r)
        r = INTEGRATOR.Router(0.0, 20.0, 0.0, 20.0)
        r.reserve_column(6.0)
        with self.assertRaises(RouteError):
            r.connect_pinned(met1, 6.0)
        self.assertEqual((r.shapes, r.used_cols), ([], {nm(6.0)}))
        self.assert_proposal_intact(r)
        self.assertIn(7.0, r.columns(0.0, 20.0, 7.0))


class PinnedColumnTests(unittest.TestCase):
    """#487: ``pinned_col`` is the one candidate a shared connector may try,
    keyword-only, in place of the router's ``columns`` proposal for that one
    call -- the device the integrator's matched-pair allocator used to get
    by swapping a lambda into ``columns``.  Omitted or ``None``, the greedy
    proposal and its order stand (the tests above pin them); supplied, the
    connector either lands there or raises: the reservation and clearance
    rules still decide, and there is no fallback to the next greedy column,
    which is the allocator's job to offer."""

    def test_the_column_is_keyword_only(self):
        met1 = Anchor("cc", "blk", "met1", 3.0, 1.0, 9.0, ())
        for name, cell, _budget, _tag, _clip in CELLS:
            with self.subTest(generator=name):
                r = cell(0.0, 20.0, 0.0, 20.0)
                with self.assertRaises(TypeError):
                    r.connect_cap(cap4_down(), 5.0)
                with self.assertRaises(TypeError):
                    r.connect_met1(met1, None, 5.0)
                self.assertEqual((r.shapes, r.used_cols), ([], set()))

    def test_cap_riser_lands_on_the_pinned_column_or_raises(self):
        """Greedy, the run's own x = 5.0 is the first candidate and lands on
        both cells, omitted and explicit ``None`` alike; pinned to 6.5, the
        same reservation and via stack land on 6.5.  A pinned column whose
        neighbour is taken is refused although the greedy 5.0 is free: no
        fallback, nothing committed."""
        for name, cell, _budget, _tag, _clip in CELLS:
            with self.subTest(generator=name):
                y = DROP_Y[name][1]
                r = cell(0.0, 20.0, 0.0, 20.0)
                self.assertEqual(r.connect_cap(cap4_down()), (5.0, y))
                r = cell(0.0, 20.0, 0.0, 20.0)
                self.assertEqual(r.connect_cap(cap4_down(), pinned_col=None),
                                 (5.0, y))
                r = cell(0.0, 20.0, 0.0, 20.0)
                self.assertEqual(r.connect_cap(cap4_down(), pinned_col=6.5),
                                 (6.5, y))
                self.assertEqual([layer for layer, _rect in r.shapes],
                                 [L_MET4, L_MET4, L_MET3, L_VIA3, L_VIA2,
                                  L_MET2])
                self.assertEqual(r.used_cols, {nm(6.0), nm(6.5), nm(7.0)})
                self.assertEqual(r.trunk_y[("cc", 6.5)], [y])
                self.assertNotIn("columns", r.__dict__)
                r = cell(0.0, 20.0, 0.0, 20.0)
                r.reserve_column(6.0)
                with self.assertRaises(RouteError) as ctx:
                    r.connect_cap(cap4_down(), pinned_col=6.5)
                self.assertEqual(str(ctx.exception),
                                 "no met4 riser for cc at ccm")
                self.assertEqual((r.shapes, r.used_cols), ([], {nm(6.0)}))
                self.assertNotIn("columns", r.__dict__)

    def test_met1_trunk_lands_on_the_pinned_column_or_raises(self):
        """Greedy, the strap's midpoint 5.0 is the first candidate and the
        via lands on it with no jog, omitted and explicit ``None`` alike;
        pinned to 12.0, off the strap, the one met1 jog reaches it.  A
        pinned column already taken is refused although 5.0 is free: no
        fallback, nothing committed, and the exhaust message counts the one
        candidate there was."""
        met1 = Anchor("cc", "blk", "met1", 3.0, 1.0, 9.0, ())
        for name, cell, _budget, _tag, _clip in CELLS:
            with self.subTest(generator=name):
                r = cell(0.0, 20.0, 0.0, 20.0)
                self.assertEqual(r.connect_met1(met1), (5.0, 3.0))
                r = cell(0.0, 20.0, 0.0, 20.0)
                self.assertEqual(r.connect_met1(met1, pinned_col=None),
                                 (5.0, 3.0))
                r = cell(0.0, 20.0, 0.0, 20.0)
                self.assertEqual(r.connect_met1(met1, pinned_col=12.0),
                                 (12.0, 3.0))
                self.assertEqual([layer for layer, _rect in r.shapes],
                                 [L_MET1, L_VIA])
                self.assertEqual(r.used_cols, {nm(12.0)})
                self.assertNotIn("columns", r.__dict__)
                r = cell(0.0, 20.0, 0.0, 20.0)
                r.reserve_column(6.0)
                with self.assertRaises(RouteError) as ctx:
                    r.connect_met1(met1, pinned_col=6.0)
                self.assertEqual(str(ctx.exception),
                                 "no free met2 column for cc at blk y=3.0: "
                                 "1 columns already taken, "
                                 "1 free within the budget")
                self.assertEqual((r.shapes, r.used_cols), ([], {nm(6.0)}))
                self.assertNotIn("columns", r.__dict__)


class FinishTrunksTests(unittest.TestCase):
    """One shared finish: a trunk whose column collected a single via y
    (zero height) emits nothing; a real span emits one net-tagged met2 vwire
    and grows the net's wire length."""

    def met2_shapes(self, r):
        return [rect for layer, rect in r.shapes if layer == L_MET2]

    def test_single_via_y_emits_nothing(self):
        # The measured degenerate case (#201): one via y on the column, no
        # spine -- a WIRE_UM x WIRE_UM met2 square would be pure DRC surface.
        r = Router(0.0, 10.0, 0.0, 10.0)
        r.trunk_y[("n", 5.0)].append(2.0)
        r.finish_trunks()
        self.assertEqual(self.met2_shapes(r), [])
        self.assertNotIn("n", r.wire_um)

    def test_two_vias_at_one_y_still_zero_height(self):
        r = Router(0.0, 10.0, 0.0, 10.0)
        r.trunk_y[("n", 5.0)].extend([2.0, 2.0])
        r.finish_trunks()
        self.assertEqual(self.met2_shapes(r), [])

    def test_real_span_emits_one_tagged_vwire(self):
        r = Router(0.0, 10.0, 0.0, 10.0)
        r.trunk_y[("n", 5.0)].extend([4.0, 1.0])
        r.finish_trunks()
        got = self.met2_shapes(r)
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0].as_um(), Rect.vwire(5.0, 1.0, 4.0, WIRE_UM).as_um())
        self.assertEqual(r.by_net[("n", L_MET2)], [got[0]])
        self.assertAlmostEqual(r.wire_um["n"], 3.0, places=9)

    def test_zero_height_trunk_dropped_normal_trunk_kept(self):
        # Both cases in one dict, sorted order: the skip is per trunk, not
        # per router.
        r = Router(0.0, 10.0, 0.0, 10.0)
        r.trunk_y[("n", 5.0)].append(2.0)
        r.trunk_y[("m", 6.0)].extend([7.0, 3.0])
        r.finish_trunks()
        got = self.met2_shapes(r)
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0].as_um(),
                         Rect.vwire(6.0, 3.0, 7.0, WIRE_UM).as_um())
        self.assertEqual(sorted(r.by_net), [("m", L_MET2)])

    def test_base_router_tags_trunks_without_subclass_help(self):
        # The unification's measured case (#239): the shared finish names the
        # net itself, so a bare Router -- no subclass override at all --
        # still lands its met2 trunks in by_net.
        r = Router(0.0, 50.0, 0.0, 50.0)
        r.trunk_y[("vout", 10.0)].extend([2.0, 8.0])
        r.finish_trunks()
        self.assertEqual(sorted(r.by_net), [("vout", L_MET2)])
        self.assertEqual(len(self.met2_shapes(r)), 1)


class ConnectMet1BudgetTests(unittest.TestCase):
    """Each subclass resolves its own COL_BUDGET; the richer exhaust message
    carries the taken/free counts; an explicit argument overrides the class.

    The setup is the honest kind of 24-vs-48 difference: `columns()` only
    proposes free columns and rejection is monotone in each candidate's own
    jog metal, so the two budgets can only diverge when the failing prefix
    and the succeeding tail pick *different pads*.  The anchor straps two li1
    pads (28.0 near, 38.0 far); candidates nearer than the 33.0 pad tie climb
    at 28.0, whose vwire a blocker crosses, and candidates beyond it climb at
    38.0, clear of every blocker.  Rank 25+ is the first pad-38 candidate, so
    a 24-column budget dies on every jog track while a 48-column budget
    lands."""

    SPAN = (20.1, 20.4)          # strictly between two 0.5-grid columns
    WINDOW = (22.5, 42.0)        # x_lo keeps candidates one-sided (right)

    def padded_router(self, cls):
        r = cls(*self.WINDOW, 0.0, 10.0)
        a = Anchor("n", "blk", "met1", 3.0, self.SPAN[0], self.SPAN[1], (),
                   pad_xs=(28.0, 38.0), jog_um=1.0)
        cols = r.columns(a.x0, a.x1, a.xmid)
        # One-sided proposal: every candidate sits right of the strap, rank
        # order is plain ascending column, and the pad tie at 33.0 splits the
        # ranks: 20.5..33.0 climb at 28.0, 33.5.. climb at 38.0.
        self.assertEqual(cols[0], 20.5)
        self.assertEqual(len([c for c in cols if c <= 33.0]), 26)
        self.assertEqual(cols[26], 33.5)
        # Track-1 flank: every one-sided hwire reaches x=20.67, so a flank
        # at 20.55 rejects the whole track ...
        flank = Rect.um(20.55, 2.86, 25.0, 3.14)
        # ... and the pad-28 vwire (x 27.83..28.17) crosses this band on both
        # jog tracks, while the pad-38 vwire at x 37.83..38.17 clears it.
        band = Rect.um(27.5, 3.19, 28.5, 3.31)
        for b in (flank, band):
            for bucket in range(b.y0 // BUCKET_NM, b.y1 // BUCKET_NM + 1):
                r.met1_index[bucket].append(("blocker", b))
        return r, a

    def test_budget24_exhausts_with_counts_in_message(self):
        r, a = self.padded_router(Budget24)
        with self.assertRaises(RouteError) as ctx:
            r.connect_met1(a)
        msg = str(ctx.exception)
        self.assertIn("no free met2 column for n at blk y=3.0", msg)
        self.assertIn("0 columns already taken", msg)
        self.assertIn("24 free within the budget", msg)

    def test_budget48_lands_on_a_pad38_column(self):
        r, a = self.padded_router(Budget48)
        col, y = r.connect_met1(a)
        # Rank 27 (33.5) is the first pad-38 candidate; its vwire clears the
        # band, so the landing is one jog up, at the second track y=2.5.
        self.assertEqual((col, y), (33.5, 2.5))
        self.assertIn(nm(col), r.used_cols)
        vias = [rect.as_um() for layer, rect in r.shapes if layer == L_VIA]
        self.assertEqual(vias, [Rect.centred(col, y, VIA_UM, VIA_UM).as_um()])
        self.assertEqual(r.trunk_y[("n", col)], [y])

    def test_explicit_argument_overrides_the_class_attribute(self):
        r, a = self.padded_router(Budget24)
        self.assertEqual(r.connect_met1(a, col_budget=48), (33.5, 2.5))
        r48, a48 = self.padded_router(Budget48)
        with self.assertRaises(RouteError):
            r48.connect_met1(a48, col_budget=24)

    def test_in_span_landing_takes_first_free_column(self):
        # No blockers: the anchor spans its columns, so the search takes the
        # nearest one on the strap's own y with no jog metal at all -- and
        # books via, trunk and column for it.
        r = Budget48(0.0, 40.0, 0.0, 10.0)
        a = wide_anchor()
        first_free = r.columns(a.x0, a.x1, a.xmid)[0]
        col, y = r.connect_met1(a)
        self.assertEqual((col, y), (first_free, a.y))
        self.assertNotIn(a.net, r.wire_um)  # no jog: no met1 wire length
        vias = [rect.as_um() for layer, rect in r.shapes if layer == L_VIA]
        self.assertEqual(vias, [Rect.centred(col, y, VIA_UM, VIA_UM).as_um()])
        self.assertEqual(r.trunk_y[("n", col)], [y])


if __name__ == "__main__":
    unittest.main()
