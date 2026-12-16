FeatureScript 3149;
import(path : "onshape/std/common.fs", version : "3149.0");

// Project Susanoo - SUS-A1 observation UAV and self-centring dock (concept layout, not a released design).
// Millimetres. Origin = centre of the dock deck's top face. x = lateral, f = forward (world -Y), z = up.

const ROLES = {
        "armor" : color(0.87, 0.88, 0.90),
        "plate" : color(0.13, 0.17, 0.40),
        "frame" : color(0.17, 0.18, 0.21),
        "carbon" : color(0.10, 0.10, 0.11),
        "gold" : color(0.86, 0.62, 0.18),
        "metal" : color(0.62, 0.64, 0.67),
        "glow" : color(0.15, 0.85, 1.0),
        "safety" : color(0.85, 0.12, 0.10),
        "pcb" : color(0.05, 0.40, 0.25),
        "cell" : color(0.15, 0.60, 0.35),
        "black" : color(0.03, 0.03, 0.03),
        "white" : color(0.96, 0.96, 0.96)
    };

const LIFT_BOUNDS = { (millimeter) : [0, 0, 1000] } as LengthBoundSpec;

const MOTOR = 175;      // motor offset from centre in x and f (495 mm diagonal wheelbase)
const PROP_R = 127;     // 10 inch propeller
const GUARD_RI = 138;
const GUARD_RO = 141;
const FOOT = 120;       // half size of the square docking frame
const BAR_Z = 10;       // docking frame centreline height when seated

function P(x, f, z)
{
    return vector(x, -f, z) * millimeter;
}

function solids(id is Id)
{
    return qBodyType(qCreatedBy(id, EntityType.BODY), BodyType.SOLID);
}

function finish(context is Context, id is Id, name, role)
{
    setProperty(context, { "entities" : solids(id), "propertyType" : PropertyType.NAME, "value" : name });
    setProperty(context, { "entities" : solids(id), "propertyType" : PropertyType.APPEARANCE, "value" : ROLES[role] });
    setAttribute(context, { "entities" : solids(id), "name" : "susLabel", "attribute" : name });
}

function extrudeSketch(context is Context, id is Id, reg is Query, dir is Vector, depth, ch)
{
    opExtrude(context, id + "e", { "entities" : reg, "direction" : dir, "endBound" : BoundingType.BLIND, "endDepth" : depth * millimeter });
    if (ch > 0)
    {
        try silent
        {
            opChamfer(context, id + "c", { "entities" : qAdjacent(qCapEntity(id + "e", CapType.END, EntityType.FACE), AdjacencyType.EDGE, EntityType.EDGE),
                        "chamferType" : ChamferType.EQUAL_OFFSETS, "width" : ch * millimeter });
        }
    }
    opDeleteBodies(context, id + "d", { "entities" : qCreatedBy(id + "s", EntityType.BODY) });
}

function polygon(context is Context, id is Id, pln is Plane, pts is array)
{
    var v = [];
    for (var p in pts)
        v = append(v, vector(p[0], p[1]) * millimeter);
    v = append(v, v[0]);
    const sk = newSketchOnPlane(context, id, { "sketchPlane" : pln });
    skPolyline(sk, "p", { "points" : v });
    skSolve(sk);
    return qSketchRegion(id);
}

// Flat part: top-view outline [[x, f], ...] from z0 to z1.
function flat(context is Context, id is Id, pts is array, z0, z1, ch, name, role)
{
    var v = [];
    for (var p in pts)
        v = append(v, [p[0], -p[1]]);
    extrudeSketch(context, id, polygon(context, id + "s", plane(P(0, 0, z0), vector(0, 0, 1), vector(1, 0, 0)), v), vector(0, 0, 1), z1 - z0, ch);
    finish(context, id, name, role);
}

function oct(hx, f0, f1, c)
{
    return [[-hx + c, f0], [hx - c, f0], [hx, f0 + c], [hx, f1 - c], [hx - c, f1], [-hx + c, f1], [-hx, f1 - c], [-hx, f0 + c]];
}

function rect(x0, x1, f0, f1)
{
    return [[x0, f0], [x1, f0], [x1, f1], [x0, f1]];
}

// Annulus about a vertical axis.
function ring(context is Context, id is Id, x, f, ro, ri, z0, z1, name, role)
{
    const sk = newSketchOnPlane(context, id + "s", { "sketchPlane" : plane(P(x, f, z0), vector(0, 0, 1), vector(1, 0, 0)) });
    skCircle(sk, "o", { "center" : vector(0, 0) * millimeter, "radius" : ro * millimeter });
    skCircle(sk, "i", { "center" : vector(0, 0) * millimeter, "radius" : ri * millimeter });
    skSolve(sk);
    extrudeSketch(context, id, qSketchRegion(id + "s", true), vector(0, 0, 1), z1 - z0, 0);
    finish(context, id, name, role);
}

function cyl(context is Context, id is Id, a, b, r, name, role)
{
    fCylinder(context, id, { "bottomCenter" : P(a[0], a[1], a[2]), "topCenter" : P(b[0], b[1], b[2]), "radius" : r * millimeter });
    finish(context, id, name, role);
}

function ball(context is Context, id is Id, c, r, name, role)
{
    opSphere(context, id, { "center" : P(c[0], c[1], c[2]), "radius" : r * millimeter });
    finish(context, id, name, role);
}

// Lofted body from octagon sections [z, hx, f0, f1, corner].
function loftStack(context is Context, id is Id, secs is array, name, role)
{
    var regs = [];
    for (var i = 0; i < size(secs); i += 1)
    {
        var v = [];
        for (var p in oct(secs[i][1], secs[i][2], secs[i][3], secs[i][4]))
            v = append(v, [p[0], -p[1]]);
        regs = append(regs, polygon(context, id + ("s" ~ i), plane(P(0, 0, secs[i][0]), vector(0, 0, 1), vector(1, 0, 0)), v));
    }
    var tools = [];
    for (var i = 0; i < size(secs) - 1; i += 1)
    {
        opLoft(context, id + ("l" ~ i), { "profileSubqueries" : [regs[i], regs[i + 1]] });
        tools = append(tools, qCreatedBy(id + ("l" ~ i), EntityType.BODY));
    }
    if (size(tools) > 1)
        opBoolean(context, id + "u", { "tools" : qUnion(tools), "operationType" : BooleanOperationType.UNION });
    for (var i = 0; i < size(secs); i += 1)
        opDeleteBodies(context, id + ("d" ~ i), { "entities" : qCreatedBy(id + ("s" ~ i), EntityType.BODY) });
    finish(context, id, name, role);
}

// Hollow a body to a wall thickness, opening the faces nearest the given centreline heights.
function hollow(context is Context, id is Id, body is Id, heights is array, wall)
{
    var open = [];
    for (var z in heights)
        open = append(open, qClosestTo(qOwnedByBody(solids(body), EntityType.FACE), P(0, 0, z)));
    opShell(context, id, { "entities" : qUnion(open), "thickness" : -wall * millimeter });
}

// ---------------------------------------------------------------- aircraft

function buildUav(context is Context, id is Id, showGuards, showFairing)
{
    // Core: two carbon plates with the arm tubes clamped between them.
    flat(context, id + "bot", oct(45, -112, 112, 20), 85, 87, 0, "Bottom plate (2 mm carbon)", "carbon");
    flat(context, id + "top", oct(45, -112, 112, 20), 106, 108, 0, "Top plate (2 mm carbon)", "carbon");

    var n = 0;
    for (var sx in [1, -1])
    {
        for (var sf in [1, -1])
        {
            const x = MOTOR * sx;
            const f = MOTOR * sf;
            const k = "q" ~ n;
            const tag = (sf > 0 ? "Front " : "Rear ") ~ (sx > 0 ? "left " : "right ");
            cyl(context, id + (k ~ "arm"), [30 * sx, 30 * sf, 96.5], [x, f, 96.5], 8, tag ~ "arm (16 mm carbon tube)", "carbon");
            flat(context, id + (k ~ "clamp"), rect(min(26 * sx, 43 * sx), max(26 * sx, 43 * sx), min(26 * sf, 60 * sf), max(26 * sf, 60 * sf)), 87, 106, 0, tag ~ "arm clamp", "metal");
            cyl(context, id + (k ~ "mnt"), [x, f, 86], [x, f, 111], 23, tag ~ "motor mount", "gold");
            cyl(context, id + (k ~ "mot"), [x, f, 111], [x, f, 143], 17.5, tag ~ "motor (2814 class)", "frame");
            cyl(context, id + (k ~ "bell"), [x, f, 128], [x, f, 140], 17.9, tag ~ "motor bell band", "gold");

            // Two-blade 10 inch propeller; diagonal pairs are mirrored (opposite rotation).
            const h = sx * sf;
            const ca = cos((20 + 55 * n) * degree);
            const sa = sin((20 + 55 * n) * degree);
            var blade = [];
            for (var p in [[0, 7], [25, 13], [60, 12], [105, 8], [126, 3], [126, -1], [105, -5], [60, -8], [25, -8], [0, -7], [-25, -13], [-60, -12], [-105, -8], [-126, -3], [-126, 1], [-105, 5], [-60, 8], [-25, 8]])
                blade = append(blade, [x + p[0] * ca - p[1] * h * sa, f + p[0] * sa + p[1] * h * ca]);
            flat(context, id + (k ~ "prop"), blade, 146, 149, 0, tag ~ "propeller (10 in)", "frame");
            cyl(context, id + (k ~ "hub"), [x, f, 143], [x, f, 154], 8, tag ~ "propeller nut", "gold");

            if (showGuards)
            {
                ring(context, id + (k ~ "hoop"), x, f, GUARD_RO, GUARD_RI, 112, 160, tag ~ "guard ring", "plate");
                ring(context, id + (k ~ "lip"), x, f, GUARD_RO + 3, GUARD_RI, 156, 161, tag ~ "guard lip", "gold");
                for (var j = 0; j < 4; j += 1)
                {
                    const a = (j * 90) * degree;
                    const c = cos(a);
                    const s = sin(a);
                    var spoke = [];
                    for (var p in [[18, -4], [139, -2.5], [139, 2.5], [18, 4]])
                        spoke = append(spoke, [x + p[0] * c - p[1] * s, f + p[0] * s + p[1] * c]);
                    flat(context, id + (k ~ "sp" ~ j), spoke, 112, 120, 0, tag ~ "guard spoke " ~ (j + 1), "plate");
                }
            }

            // Leg from the core to the docking frame.
            cyl(context, id + (k ~ "leg"), [42 * sx, 78 * sf, 86], [FOOT * sx, 92 * sf, BAR_Z], 5, tag ~ "leg (10 mm carbon tube)", "carbon");
            ball(context, id + (k ~ "corner"), [FOOT * sx, FOOT * sf, BAR_Z], 6, tag ~ "frame corner", "metal");
            n += 1;
        }
    }

    // Square docking frame: it drops into the tray, centres itself and is what the latches hold.
    for (var s in [1, -1])
    {
        const a = s > 0 ? "Left " : "Right ";
        const b = s > 0 ? "Front " : "Rear ";
        cyl(context, id + ("bx" ~ (s + 1)), [FOOT * s, -FOOT, BAR_Z], [FOOT * s, FOOT, BAR_Z], 6, a ~ "docking bar", "carbon");
        cyl(context, id + ("bf" ~ (s + 1)), [-FOOT, FOOT * s, BAR_Z], [FOOT, FOOT * s, BAR_Z], 6, b ~ "docking bar", "carbon");
        cyl(context, id + ("slv" ~ (s + 1)), [FOOT * s, -22, BAR_Z], [FOOT * s, 22, BAR_Z], 7, a ~ "steel latch sleeve", "metal");
    }
    flat(context, id + "cont", rect(-32, 32, -116, -100), 6, 16, 0, "Charging contact block (recessed pads)", "frame");
    flat(context, id + "latchsw", rect(106, 113, -40, -26), 5, 17, 0, "Latch sensor (motor enable)", "safety");

    // Belly: slide-out battery, camera and landing sensors.
    if (showFairing)
        flat(context, id + "batt", oct(35, -112, 48, 8), 55, 85, 0, "Battery cassette (6S1P 21700)", "plate");
    else
        for (var i = 0; i < 3; i += 1)
            for (var j = 0; j < 2; j += 1)
                cyl(context, id + ("cell" ~ i ~ j), [-22 + 22 * i, -108 + 76 * j, 70], [-22 + 22 * i, -38 + 76 * j, 70], 10.8, "21700 cell", "cell");
    flat(context, id + "pull", rect(-18, 18, -120, -112), 62, 78, 0, "Battery pull handle", "safety");
    flat(context, id + "irs", rect(-30, -6, 61, 81), 72, 85, 0, "Beacon sensor", "frame");
    cyl(context, id + "irl", [-18, 71, 69], [-18, 71, 72], 6, "Beacon sensor lens", "glow");
    flat(context, id + "rng", rect(6, 30, 61, 81), 74, 85, 0, "Rangefinder", "frame");
    flat(context, id + "gim", rect(-22, 22, 83, 101), 74, 85, 0, "Gimbal base", "frame");
    ball(context, id + "cam", [0, 96, 60], 19, "Camera ball", "armor");
    cyl(context, id + "lens", [0, 108, 56], [0, 119, 53], 9, "Camera lens", "glow");

    // Electronics.
    flat(context, id + "esc", rect(-21, 21, -22, 22), 89, 97, 0, "4-in-1 motor controller", "pcb");
    flat(context, id + "sw", rect(-18, 18, -98, -64), 88, 100, 0, "Motor-bus switch (hardware enable)", "safety");
    flat(context, id + "fc", rect(-19.5, 19.5, -27, 27), 111, 127.2, 0, "Pixhawk 6C Mini", "frame");
    flat(context, id + "cc", rect(-15, 15, 33, 98), 110, 119, 0, "Companion computer", "pcb");
    flat(context, id + "rad", rect(-17, 17, -100, -55), 110, 119, 0, "Data radio and Remote ID", "pcb");
    if (showFairing)
    {
        loftStack(context, id + "shell", [[108, 44, -110, 110, 20], [134, 39, -98, 96, 18], [154, 22, -70, 62, 12]], "Top fairing (1.6 mm shell)", "armor");
        hollow(context, id + "shellh", id + "shell", [108], 1.6);
        loftStack(context, id + "stripe", [[112, 44.4, -110, 109.5, 20], [117, 43.6, -107.5, 107, 20]], "Fairing stripe", "plate");
        hollow(context, id + "stripeh", id + "stripe", [112, 117], 1);
        flat(context, id + "nose", rect(-18, 18, 94, 105), 122, 127, 0, "Front light", "glow");
    }
    cyl(context, id + "mast", [0, -48, 108], [0, -48, 176], 4, "GNSS mast", "carbon");
    cyl(context, id + "gnss", [0, -48, 176], [0, -48, 190], 25, "GNSS and compass", "armor");
}

// ---------------------------------------------------------------- dock

// roof: the dock sits in the CL-06C roof bay, so the charger box is shallow and there is no pylon foot or trim skirt.
function buildDock(context is Context, id is Id, latched, roof)
{
    flat(context, id + "deck", oct(330, -330, 330, 100), -12, 0, 3, "Dock deck (aluminium)", "plate");
    ring(context, id + "halo", 0, 0, 312, 306, 0, 1.5, "Dock ring marking", "gold");
    if (roof)
        loftStack(context, id + "box", [[-60, 135, -125, 125, 28], [-12, 150, -140, 140, 30]], "Charger and latch controller box", "frame");
    else
    {
        flat(context, id + "rim", oct(334, -334, 334, 101), -16, -12, 0, "Dock deck trim", "gold");
        loftStack(context, id + "box", [[-92, 110, -100, 100, 25], [-16, 150, -140, 140, 30]], "Charger and latch controller box", "frame");
        flat(context, id + "mount", rect(-80, 80, -80, 80), -112, -92, 0, "Pylon mount", "metal");
    }
    flat(context, id + "fire", rect(-60, 60, -116, 56), 0, 1.5, 0, "Steel fire shield", "metal");

    // Landing marker. The cell pattern is a placeholder: print a real AprilTag.
    flat(context, id + "tagw", rect(-52, 52, -50, 54), 1.5, 2.5, 0, "Landing marker border", "white");
    flat(context, id + "tagb", rect(-44, 44, -42, 46), 2.5, 3, 0, "Landing marker", "black");
    var n = 0;
    for (var c in [[-2, 2], [0, 2], [1, 1], [-1, 1], [-2, 0], [0, 0], [2, 0], [1, -1], [-1, -2], [2, -2]])
    {
        flat(context, id + ("cell" ~ n), rect(c[0] * 13 - 6.5, c[0] * 13 + 6.5, c[1] * 13 - 4.5, c[1] * 13 + 8.5), 3, 3.4, 0, "Landing marker cell", "white");
        n += 1;
    }
    cyl(context, id + "ir", [-18, 71, 0], [-18, 71, 4], 14, "Infrared beacon", "glow");
    flat(context, id + "tag2", rect(-21, 21, 85, 127), 0, 0.5, 0, "Close-range marker border", "white");
    flat(context, id + "tag2b", rect(-17, 17, 89, 123), 0.5, 1, 0, "Close-range marker (34 mm, under the camera)", "black");

    // Sloped guide walls: 100 mm of position error slides to centre. The rear wall is split so the battery can slide out.
    const slope = [[128, 0], [228, 75], [240, 75], [240, 0]];
    for (var s in [1, -1])
    {
        var px = [];
        var pf = [];
        for (var p in slope)
        {
            px = append(px, [p[0] * s, p[1]]);
            pf = append(pf, [-p[0] * s, p[1]]);
        }
        const a = s > 0 ? "Left " : "Right ";
        const b = s > 0 ? "Front " : "Rear ";
        for (var t in [1, -1])
        {
            const f0 = t > 0 ? 34 : -112;
            const g = id + ("gx" ~ (s + 1) ~ (t + 1));
            extrudeSketch(context, g, polygon(context, g + "s", plane(P(0, f0, 0), vector(0, -1, 0), vector(1, 0, 0)), px), vector(0, -1, 0), 78, 0);
            finish(context, g, a ~ "guide wall", "armor");

            const x0 = t > 0 ? 48 : -112;
            const h = id + ("gf" ~ (s + 1) ~ (t + 1));
            extrudeSketch(context, h, polygon(context, h + "s", plane(P(x0, 0, 0), vector(1, 0, 0), vector(0, 1, 0)), pf), vector(1, 0, 0), 64, 0);
            finish(context, h, b ~ "guide wall", "armor");
        }

        // Spring-closed latch: power opens it, power loss leaves it shut.
        const d = latched ? 0 : 50;
        const L = id + ("lat" ~ (s + 1));
        var pawl = [];
        for (var p in [[106, 24], [116, 18.5], [235, 18.5], [235, 32], [112, 32]])
            pawl = append(pawl, [(p[0] + d) * s, p[1]]);
        extrudeSketch(context, L + "p", polygon(context, L + "p" + "s", plane(P(0, -13, 0), vector(0, -1, 0), vector(1, 0, 0)), pawl), vector(0, -1, 0), 26, 0);
        finish(context, L + "p", a ~ "latch pawl (steel)", "gold");
        for (var t in [1, -1])
            flat(context, L + ("h" ~ (t + 1)), rect(min(206 * s, 290 * s), max(206 * s, 290 * s), t > 0 ? 14 : -26, t > 0 ? 26 : -14), 0, 46, 2, a ~ "latch guide", "frame");
        flat(context, L + "cap", rect(min(206 * s, 290 * s), max(206 * s, 290 * s), -26, 26), 46, 52, 2, a ~ "latch cover", "frame");
        cyl(context, L + "rel", [262 * s, 0, 52], [262 * s, 0, 66], 12, a ~ "manual release", "safety");
        flat(context, L + "sw", rect(min(206 * s, 222 * s), max(206 * s, 222 * s), -10, 10), 4, 16, 0, a ~ "latch-closed switch", "pcb");
    }

    // Seat sensors under the front and rear bars (independent of the latch switches).
    for (var sx in [1, -1])
        for (var sf in [1, -1])
            cyl(context, id + ("seat" ~ (sx + 1) ~ (sf + 1)), [80 * sx, FOOT * sf, 0], [80 * sx, FOOT * sf, 4], 7, "Seat sensor", "glow");
    flat(context, id + "pins", rect(-30, 30, -114, -102), 1.5, 5.5, 0, "Shrouded charging pins", "gold");
    for (var sx in [1, -1])
        flat(context, id + ("led" ~ (sx + 1)), rect(min(235 * sx, 300 * sx), max(235 * sx, 300 * sx), 205, 217), 0, 5, 0, "Dock status light", "glow");
}

// ---------------------------------------------------------------- checks

function label(context is Context, body is Query)
{
    const name = getAttribute(context, { "entity" : body, "name" : "susLabel" });
    return name == undefined ? "unnamed" : name;
}

// Counts pairs that interfere (solid overlap, not touching) and names the first few.
function clashes(context is Context, tools is Query, targets is Query)
{
    var n = 0;
    var names = "";
    if (isQueryEmpty(context, tools) || isQueryEmpty(context, targets))
        return " not checked";
    for (var c in evCollision(context, { "tools" : tools, "targets" : targets }))
    {
        if (c['type'] != ClashType.NONE && c['type'] != ClashType.ABUT_NO_CLASS && c['type'] != ClashType.ABUT_TOOL_OUT_TARGET)
        {
            n += 1;
            if (n <= 6)
                names = names ~ " [" ~ label(context, c.toolBody) ~ " / " ~ label(context, c.targetBody) ~ "]";
        }
    }
    return " " ~ n ~ names;
}

annotation { "Feature Type Name" : "SUS-A1 UAV and dock" }
export const susA1 = defineFeature(function(context is Context, id is Id, definition is map)
    precondition
    {
        annotation { "Name" : "Height above dock" }
        isLength(definition.lift, LIFT_BOUNDS);

        annotation { "Name" : "Latches closed", "Default" : true }
        definition.latched is boolean;

        annotation { "Name" : "Show prop guards", "Default" : true }
        definition.showGuards is boolean;

        annotation { "Name" : "Show fairing", "Default" : true }
        definition.showFairing is boolean;

        annotation { "Name" : "Show dock", "Default" : true }
        definition.showDock is boolean;

        annotation { "Name" : "Place on CL-06B suit", "Default" : false }
        definition.onSuit is boolean;

        annotation { "Name" : "Place in CL-06C roof bay", "Default" : false }
        definition.onRoof is boolean;
    }
    {
        const suit = qSubtraction(qAllModifiableSolidBodies(), qNothing());
        const suitBodies = qUnion(evaluateQuery(context, suit));
        const u = id + "uav";
        buildUav(context, u, definition.showGuards, definition.showFairing);
        if (definition.lift > 0 * millimeter)
            opTransform(context, id + "lift", { "bodies" : solids(u), "transform" : transform(vector(0, 0, 1) * definition.lift) });
        const b = evBox3d(context, { "topology" : solids(u), "tight" : true });
        var report = "SUS-A1 size mm " ~ toString((b.maxCorner - b.minCorner) / millimeter);

        // Contents against structure inside the aircraft.
        var contents = [];
        for (var k in ["batt", "cell00", "cell01", "cell10", "cell11", "cell20", "cell21", "pull", "irs", "irl", "rng", "gim", "cam", "lens", "esc", "sw", "fc", "cc", "rad"])
            contents = append(contents, solids(u + k));
        var structure = [];
        for (var k in ["bot", "top", "shell", "stripe", "bx0", "bx2", "bf0", "bf2"])
            structure = append(structure, solids(u + k));
        for (var n = 0; n < 4; n += 1)
            for (var k in ["arm", "clamp", "leg", "hoop"])
                structure = append(structure, solids(u + ("q" ~ n ~ k)));
        report = report ~ " | internal clashes" ~ clashes(context, qUnion(contents), qUnion(structure));

        if (definition.showDock)
        {
            buildDock(context, id + "dock", definition.latched, definition.onRoof);
            report = report ~ " | aircraft-dock clashes" ~ clashes(context, solids(u), solids(id + "dock"));

            // Battery removal path while docked.
            fCuboid(context, id + "path", { "corner1" : P(-35, definition.onRoof ? -560 : -330, 55.2), "corner2" : P(35, -121, 84.8) });
            report = report ~ " | battery path clashes" ~ clashes(context, solids(id + "path"), qUnion([solids(id + "dock"), solids(u)]));
            opDeleteBodies(context, id + "pathd", { "entities" : solids(id + "path") });
        }

        // Sweep a disc 3 mm larger than each propeller and test it against fixed structure.
        var n = 0;
        for (var sx in [1, -1])
        {
            for (var sf in [1, -1])
            {
                fCylinder(context, id + ("sweep" ~ n), { "bottomCenter" : P(MOTOR * sx, MOTOR * sf, 142) + vector(0, 0, 1) * definition.lift,
                            "topCenter" : P(MOTOR * sx, MOTOR * sf, 153) + vector(0, 0, 1) * definition.lift, "radius" : (PROP_R + 3) * millimeter });
                const fixed = qSubtraction(solids(u), qUnion([solids(u + ("q" ~ n ~ "prop")), solids(u + ("q" ~ n ~ "hub")), solids(u + ("q" ~ n ~ "mot"))]));
                report = report ~ " | prop " ~ (n + 1) ~ " clashes" ~ clashes(context, solids(id + ("sweep" ~ n)), fixed);
                opDeleteBodies(context, id + ("sweepd" ~ n), { "entities" : solids(id + ("sweep" ~ n)) });
                n += 1;
            }
        }

        if (definition.onSuit)
        {
            opTransform(context, id + "place", { "bodies" : qUnion([solids(u), solids(id + "dock")]), "transform" : transform(P(0, -1330, 4090)) });
            report = report ~ " | suit clashes" ~ clashes(context, qUnion([solids(u), solids(id + "dock")]), suitBodies);
        }
        if (definition.onRoof)
        {
            // Deck top 12 mm above the roof base (z 4100 standing), centred 85 mm behind the hip line. Pocket the roof for the charger box.
            const rz = evBox3d(context, { "topology" : qHasAttributeWithValue("susLabel", "Roof bay base"), "tight" : true }).maxCorner[2] / millimeter + 12;
            opTransform(context, id + "roof", { "bodies" : qUnion([solids(u), solids(id + "dock")]), "transform" : transform(P(0, -85, rz)) });
            const base = qUnion([qHasAttributeWithValue("susLabel", "Roof bay base"), qHasAttributeWithValue("susLabel", "Cockpit pod"), qHasAttributeWithValue("susLabel", "Roof trim")]);
            fCuboid(context, id + "pocket", { "corner1" : P(-155, -230, rz - 64), "corner2" : P(155, 60, rz - 11) });
            opBoolean(context, id + "pocketcut", { "tools" : solids(id + "pocket"), "targets" : base, "operationType" : BooleanOperationType.SUBTRACTION });
            report = report ~ " | suit clashes" ~ clashes(context, qUnion([solids(u), solids(id + "dock")]), suitBodies);

            // Battery slides straight back out of the bay.
            fCuboid(context, id + "rpath", { "corner1" : P(-35, -645, rz + 55.2), "corner2" : P(35, -206, rz + 84.8) });
            report = report ~ " | battery path through collar" ~ clashes(context, solids(id + "rpath"), suitBodies);
            opDeleteBodies(context, id + "rpathd", { "entities" : solids(id + "rpath") });

            const helmet = qHasAttributeWithValue("susLabel", "Pilot helmet");
            if (!isQueryEmpty(context, helmet))
                for (var k in ["q0prop", "q1prop", "q2prop", "q3prop"])
                    report = report ~ " | " ~ k ~ " to helmet mm " ~ round(evDistance(context, { "side0" : solids(u + k), "side1" : helmet }).distance / millimeter);
        }
        println(report);
    }, { "lift" : 0 * millimeter, "latched" : true, "showGuards" : true, "showFairing" : true, "showDock" : true, "onSuit" : false, "onRoof" : false });
