FeatureScript 3149;
import(path : "onshape/std/common.fs", version : "3149.0");

// Project Susanoo - CL-06B headless pod mecha (concept layout, placeholder geometry, not a design).
// Keeps CL-05's leg joint positions, hatch size, claw arms and rear dock; restyles everything around them.
// Millimetres. x = lateral, f = forward (world -Y), z = up. Lateral ranges are "outward positive";
// a frame's m (+1 pilot's left, -1 right) mirrors them. Densities are placeholders (kg/m^3).

const ROLES = {
        "armor" : { "c" : color(0.87, 0.88, 0.90), "rho" : 450 },
        "plate" : { "c" : color(0.13, 0.17, 0.40), "rho" : 700 },
        "frame" : { "c" : color(0.17, 0.18, 0.21), "rho" : 900 },
        "gold" : { "c" : color(0.86, 0.62, 0.18), "rho" : 900 },
        "glow" : { "c" : color(0.15, 0.85, 1.0), "rho" : 300 },
        "glass" : { "c" : color(0.35, 0.75, 0.95, 0.28), "rho" : 1200 },
        "rotor" : { "c" : color(0.35, 0.75, 0.95, 0.35), "rho" : 50 },
        "safety" : { "c" : color(0.85, 0.12, 0.10), "rho" : 800 },
        "suit" : { "c" : color(0.95, 0.42, 0.08), "rho" : 1000 },
        "helmet" : { "c" : color(0.95, 0.95, 0.95), "rho" : 1000 },
        "person" : { "c" : color(0.60, 0.63, 0.68), "rho" : 0 }
    };

const OPENING_BOUNDS = { (degree) : [0, 0, 80] } as AngleBoundSpec;

// Pod sections [z, xIn, xOut, yBack, yFront, corner]: outer skin, rim skin, cockpit cavity.
const POD = [[2420, -430, 430, -480, 420, 120], [2780, -600, 600, -600, 720, 190], [3350, -680, 680, -640, 800, 220], [3800, -600, 600, -620, 560, 200], [4080, -400, 400, -520, 200, 150]];
const POD_RIM = [[2420, -452, 452, -502, 442, 125], [2780, -622, 622, -622, 744, 195], [3350, -702, 702, -662, 824, 225], [3800, -622, 622, -642, 584, 205], [4080, -422, 422, -542, 224, 155]];
const POD_CAVITY = [[2490, -370, 370, -420, 370, 100], [2780, -535, 535, -535, 650, 170], [3350, -615, 615, -575, 730, 200], [3790, -537, 537, -560, 505, 180], [4020, -350, 350, -460, 170, 130]];

// ---------------------------------------------------------------- helpers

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
    const q = solids(id);
    setProperty(context, { "entities" : q, "propertyType" : PropertyType.NAME, "value" : name });
    setProperty(context, { "entities" : q, "propertyType" : PropertyType.APPEARANCE, "value" : ROLES[role].c });
    setAttribute(context, { "entities" : q, "name" : "susRole", "attribute" : role });
}

function tagOf(m)
{
    return m == 0 ? "" : (m > 0 ? "Left " : "Right ");
}

// Upright frame: t runs up from z.
function up(m, x, f, z)
{
    const s = m == 0 ? 1 : m;
    return { "o" : P(x * s, f, z), "X" : vector(1, 0, 0), "Y" : vector(0, -1, 0), "T" : vector(0, 0, 1), "ts" : -1, "m" : s, "tag" : tagOf(m) };
}

// Bone frame: t runs from a to b, Y is the forward side of the limb.
function bone(m, a, b)
{
    const s = m == 0 ? 1 : m;
    const A = P(a[0] * s, a[1], a[2]);
    const T = normalize(P(b[0] * s, b[1], b[2]) - A);
    const X = normalize(vector(1, 0, 0) - T * T[0]);
    return { "o" : A, "X" : X, "Y" : cross(T, X), "T" : T, "ts" : 1, "m" : s, "tag" : tagOf(m) };
}

function lat(F, a, b)
{
    return F.m > 0 ? [a, b] : [-b, -a];
}

function region(context is Context, id is Id, pln is Plane, pts is array)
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

// Stack of chamfered rectangles [t, xIn, xOut, yBack, yFront, corner] lofted pair by pair into one solid.
function stack(context is Context, id is Id, F, secs is array, name, role)
{
    var regs = [];
    var sketches = [];
    for (var i = 0; i < size(secs); i += 1)
    {
        const s = secs[i];
        const r = lat(F, s[1], s[2]);
        const c = s[5];
        const pln = plane(F.o + F.T * s[0] * millimeter, cross(F.X, F.Y), F.X);
        regs = append(regs, region(context, id + ("s" ~ i), pln, [
                            [r[0] + c, s[3]], [r[1] - c, s[3]], [r[1], s[3] + c], [r[1], s[4] - c],
                            [r[1] - c, s[4]], [r[0] + c, s[4]], [r[0], s[4] - c], [r[0], s[3] + c]]));
        sketches = append(sketches, qCreatedBy(id + ("s" ~ i), EntityType.BODY));
    }
    var parts = [];
    for (var i = 0; i < size(secs) - 1; i += 1)
    {
        opLoft(context, id + ("l" ~ i), { "profileSubqueries" : [regs[i], regs[i + 1]] });
        parts = append(parts, qCreatedBy(id + ("l" ~ i), EntityType.BODY));
    }
    if (size(parts) > 1)
        opBoolean(context, id + "u", { "tools" : qUnion(parts), "operationType" : BooleanOperationType.UNION });
    opDeleteBodies(context, id + "d", { "entities" : qUnion(sketches) });
    finish(context, id, F.tag ~ name, role);
}

function extrudeRegion(context is Context, id is Id, pln is Plane, pts is array, depth, ch)
{
    const reg = region(context, id + "s", pln, pts);
    opExtrude(context, id + "e", { "entities" : reg, "direction" : pln.normal, "endBound" : BoundingType.BLIND, "endDepth" : depth * millimeter });
    if (ch > 0)
    {
        const caps = qUnion([qCapEntity(id + "e", CapType.START, EntityType.FACE), qCapEntity(id + "e", CapType.END, EntityType.FACE)]);
        try silent
        {
            opChamfer(context, id + "c", { "entities" : qAdjacent(caps, AdjacencyType.EDGE, EntityType.EDGE),
                        "chamferType" : ChamferType.EQUAL_OFFSETS, "width" : ch * millimeter });
        }
    }
    opDeleteBodies(context, id + "d", { "entities" : qCreatedBy(id + "s", EntityType.BODY) });
}

// Side profile [[forward, t], ...] extruded laterally from a to b.
function side(context is Context, id is Id, F, pts is array, a, b, ch, name, role)
{
    const r = lat(F, a, b);
    var v = [];
    for (var p in pts)
        v = append(v, [p[0], p[1] * F.ts]);
    extrudeRegion(context, id, plane(F.o + F.X * r[0] * millimeter, F.X, F.Y), v, r[1] - r[0], ch);
    finish(context, id, F.tag ~ name, role);
}

// Front profile [[x outward, z], ...] extruded forward from f0 to f1.
function front(context is Context, id is Id, m, pts is array, f0, f1, ch, name, role)
{
    const s = m == 0 ? 1 : m;
    var v = [];
    for (var p in pts)
        v = append(v, [p[0] * s, p[1]]);
    extrudeRegion(context, id, plane(P(0, f0, 0), vector(0, -1, 0), vector(1, 0, 0)), v, f1 - f0, ch);
    finish(context, id, tagOf(m) ~ name, role);
}

function cyl(context is Context, id is Id, m, a, b, r, name, role)
{
    const s = m == 0 ? 1 : m;
    fCylinder(context, id, { "bottomCenter" : P(a[0] * s, a[1], a[2]), "topCenter" : P(b[0] * s, b[1], b[2]), "radius" : r * millimeter });
    finish(context, id, tagOf(m) ~ name, role);
}

function ball(context is Context, id is Id, c, r, name, role)
{
    opSphere(context, id, { "center" : P(c[0], c[1], c[2]), "radius" : r * millimeter });
    finish(context, id, name, role);
}

function piston(context is Context, id is Id, m, a, b, r, name)
{
    const mid = [a[0] + (b[0] - a[0]) * 0.58, a[1] + (b[1] - a[1]) * 0.58, a[2] + (b[2] - a[2]) * 0.58];
    cyl(context, id + "b", m, a, mid, r, name ~ " barrel", "frame");
    cyl(context, id + "r", m, mid, b, r * 0.55, name ~ " rod", "gold");
}

// ---------------------------------------------------------------- pod

// Cuts an opening in the tub and fills it with a flush glazed panel and rim.
// The opening bodies must already exist at id + "w" (glass) and id + "g" (glass plus rim).
function glaze(context is Context, id is Id, F, tub is Query, cavity is Query, name)
{
    const w = solids(id + "w");
    const g = solids(id + "g");
    stack(context, id + "pane", F, POD, name, "glass");
    stack(context, id + "rim", F, POD_RIM, name ~ " rim", "gold");
    const pane = solids(id + "pane");
    const rim = solids(id + "rim");
    opBoolean(context, id + "b1", { "tools" : cavity, "targets" : qUnion([pane, rim]), "operationType" : BooleanOperationType.SUBTRACTION, "keepTools" : true });
    opBoolean(context, id + "b2", { "tools" : w, "targets" : pane, "operationType" : BooleanOperationType.SUBTRACT_COMPLEMENT, "keepTools" : true });
    opBoolean(context, id + "b3", { "tools" : g, "targets" : rim, "operationType" : BooleanOperationType.SUBTRACT_COMPLEMENT, "keepTools" : true });
    opBoolean(context, id + "b4", { "tools" : w, "targets" : rim, "operationType" : BooleanOperationType.SUBTRACTION, "keepTools" : true });
    opBoolean(context, id + "b5", { "tools" : g, "targets" : tub, "operationType" : BooleanOperationType.SUBTRACTION, "keepTools" : true });
    opDeleteBodies(context, id + "bd", { "entities" : qUnion([w, g]) });
}

function buildPod(context is Context, id is Id, canopyAngle, hatchAngle)
{
    const F = up(0, 0, 0, 0);
    stack(context, id + "tub", F, POD, "Cockpit pod", "armor");
    stack(context, id + "cav", F, POD_CAVITY, "cavity", "frame");
    const tub = solids(id + "tub");
    const cav = solids(id + "cav");
    opBoolean(context, id + "hollow", { "tools" : cav, "targets" : tub, "operationType" : BooleanOperationType.SUBTRACTION, "keepTools" : true });

    // Raked canopy.
    const C = id + "canopy";
    front(context, C + "w", 0, [[-290, 3975], [290, 3975], [430, 3720], [470, 3350], [400, 3060], [210, 2910], [-210, 2910], [-400, 3060], [-470, 3350], [-430, 3720]], 60, 1000, 0, "w", "frame");
    front(context, C + "g", 0, [[-315, 4015], [315, 4015], [473, 3728], [514, 3346], [436, 3030], [224, 2866], [-224, 2866], [-436, 3030], [-514, 3346], [-473, 3728]], 60, 1000, 0, "g", "frame");
    glaze(context, C, F, tub, cav, "Canopy");
    if (canopyAngle > 0 * degree)
        opTransform(context, id + "copen", { "bodies" : qUnion([solids(C + "pane"), solids(C + "rim")]),
                    "transform" : rotationAround(line(P(0, 390, 3990), vector(-1, 0, 0)), canopyAngle) });

    // Side windows double as the emergency hatches (620 x 720, sill flush with the shoulder step).
    for (var m in [1, -1])
    {
        const k = m > 0 ? "L" : "R";
        const S = up(m, 0, 0, 0);
        const H = id + ("hatch" ~ k);
        side(context, H + "w", S, [[-310, 3165], [130, 3165], [185, 3230], [185, 3700], [90, 3815], [-270, 3815], [-365, 3700], [-365, 3230]], 400, 900, 0, "w", "frame");
        side(context, H + "g", S, [[-330, 3130], [150, 3130], [220, 3215], [220, 3715], [108, 3850], [-288, 3850], [-400, 3715], [-400, 3215]], 400, 900, 0, "g", "frame");
        glaze(context, H, S, tub, cav, "Escape hatch");
        side(context, H + "rel", S, [[-160, 3190], [-20, 3190], [-20, 3222], [-160, 3222]], 655, 725, 5, "Escape hatch release", "safety");
        if (hatchAngle > 0 * degree)
            opTransform(context, id + ("hopen" ~ k), { "bodies" : qUnion([solids(H + "pane"), solids(H + "rim"), solids(H + "rel")]),
                        "transform" : rotationAround(line(P(615 * m, 0, 3850), vector(0, -m, 0)), hatchAngle) });
    }
    opDeleteBodies(context, id + "cavd", { "entities" : cav });

    // Armoured brow with a sensor strip: the pod itself is the face, there is no head.
    stack(context, id + "brow", F, [[4015, -425, 425, -550, 315, 150], [4090, -435, 435, -570, 400, 160], [4160, -330, 330, -490, 250, 130]], "Brow armour", "armor");
    stack(context, id + "browg", F, [[4080, -443, 443, -578, 403, 164], [4098, -435, 435, -570, 402, 161]], "Brow trim", "gold");
    stack(context, id + "strip", F, [[4028, -200, 200, 250, 350, 20], [4062, -210, 210, 280, 386, 20]], "Sensor strip", "glow");

    // Protective bars over the roof, carried over from CL-05.
    for (var m in [1, -1])
    {
        const k = m > 0 ? "L" : "R";
        cyl(context, id + ("rb1" ~ k), m, [310, 120, 4110], [290, -10, 4265], 30, "Roll bar front post", "gold");
        cyl(context, id + ("rb2" ~ k), m, [290, -10, 4265], [290, -380, 4265], 30, "Roll bar rail", "gold");
        cyl(context, id + ("rb3" ~ k), m, [290, -380, 4265], [310, -480, 4110], 30, "Roll bar rear post", "gold");
        ball(context, id + ("rb4" ~ k), [290 * m, -10, 4265], 30, tagOf(m) ~ "Roll bar joint", "gold");
        ball(context, id + ("rb5" ~ k), [290 * m, -380, 4265], 30, tagOf(m) ~ "Roll bar joint", "gold");

        const S = up(m, 0, 0, 0);
        stack(context, id + ("chk" ~ k), S, [[2860, 430, 590, 400, 690, 50], [3120, 510, 750, 350, 845, 80], [3400, 540, 775, 350, 815, 80], [3540, 560, 700, 370, 650, 50]], "Cheek armour", "armor");
        stack(context, id + ("chkp" ~ k), S, [[3290, 575, 740, 500, 836, 45], [3400, 575, 738, 500, 824, 45]], "Cheek inlay", "plate");
        side(context, id + ("lamp" ~ k), S, [[780, 3165], [862, 3165], [858, 3215], [780, 3215]], 565, 690, 0, "Work lamp", "glow");
    }

    // Layered chin plates under the canopy.
    for (var i = 0; i < 3; i += 1)
    {
        const z = 2425 + 128 * i;
        const f = 420 + (z - 2420) * 0.833;
        const w = 315 + 30 * i;
        stack(context, id + ("chin" ~ i), F, [[z, -w, w, f - 40, f + 52, 28], [z + 155, -w - 30, w + 30, f + 89, f + 152, 28]], "Chin plate " ~ (i + 1), "plate");
        stack(context, id + ("ching" ~ i), F, [[z - 10, -w - 4, w + 4, f - 30, f + 56, 28], [z + 8, -w - 6, w + 6, f - 20, f + 68, 28]], "Chin trim " ~ (i + 1), "gold");
    }

    // Pelvis.
    stack(context, id + "pelvis", F, [[2110, -190, 190, -190, 190, 60], [2250, -330, 330, -290, 270, 80], [2440, -370, 370, -400, 350, 100]], "Pelvis frame", "frame");
    front(context, id + "shield", 0, [[-150, 2400], [150, 2400], [180, 2260], [90, 2010], [0, 1950], [-90, 2010], [-180, 2260]], 265, 350, 22, "Pelvis shield", "armor");
    front(context, id + "emblem", 0, [[0, 2340], [55, 2240], [0, 2110], [-55, 2240]], 348, 370, 5, "Pelvis emblem", "gold");
}

// ---------------------------------------------------------------- limbs

function buildArm(context is Context, id is Id, m)
{
    const S = up(m, 0, 0, 0);
    const sh = [940, 40, 2860];
    const el = [960, 712, 2188];
    const wr = [960, 1030, 1400];

    cyl(context, id + "yoke", m, [540, 0, 2860], [900, 0, 2860], 165, "Shoulder yoke", "frame");
    stack(context, id + "sho", S, [[2620, 780, 1070, -230, 230, 70], [2790, 730, 1150, -350, 330, 100], [3000, 715, 1150, -400, 320, 90], [3095, 715, 1090, -400, 270, 70]], "Shoulder armour", "armor");
    stack(context, id + "shog", S, [[2985, 712, 1160, -409, 329, 92], [3012, 712, 1158, -409, 327, 92]], "Shoulder trim", "gold");
    stack(context, id + "step", S, [[3090, 690, 1100, -410, 270, 50], [3130, 690, 1100, -410, 270, 50]], "Escape step", "frame");
    for (var i = 0; i < 5; i += 1)
        side(context, id + ("grip" ~ i), S, [[-340 + 125 * i, 3126], [-315 + 125 * i, 3126], [-315 + 125 * i, 3138], [-340 + 125 * i, 3138]], 740, 1060, 0, "Step grip", "gold");
    for (var i = 0; i < 3; i += 1)
    {
        const z = 2835 - 128 * i;
        const o = 28 * i;
        const w = 320 - 14 * i;
        stack(context, id + ("sode" ~ i), S, [[z, 1162 + o, 1192 + o, -w, w, 10], [z + 160, 1136 + o, 1166 + o, -w, w, 10]], "Shoulder plate " ~ (i + 1), "plate");
        stack(context, id + ("sodeg" ~ i), S, [[z - 12, 1158 + o, 1200 + o, -w - 4, w + 4, 10], [z + 8, 1155 + o, 1197 + o, -w - 4, w + 4, 10]], "Shoulder plate trim " ~ (i + 1), "gold");
    }

    const U = bone(m, sh, el);
    side(context, id + "ub", U, [[-85, 0], [85, 0], [85, 950], [-85, 950]], -85, 85, 0, "Upper arm frame", "frame");
    stack(context, id + "ua", U, [[300, -145, 150, -150, 150, 50], [480, -165, 172, -175, 170, 60], [790, -135, 140, -140, 135, 45]], "Upper arm armour", "armor");
    side(context, id + "up", U, [[-90, 420], [80, 400], [110, 500], [60, 720], [-90, 740]], 140, 192, 14, "Upper arm plate", "plate");
    piston(context, id + "uc", m, [950, 380, 2860], [960, 860, 2230], 42, "Elbow actuator");

    cyl(context, id + "ej", m, [775, 712, 2188], [1145, 712, 2188], 140, "Elbow joint", "frame");
    cyl(context, id + "ec", m, [752, 712, 2188], [1168, 712, 2188], 82, "Elbow pin", "gold");

    const L = bone(m, el, wr);
    stack(context, id + "fa", L, [[90, -145, 150, -155, 155, 50], [290, -205, 215, -225, 215, 80], [620, -185, 195, -185, 185, 70], [765, -145, 150, -145, 145, 50]], "Forearm armour", "armor");
    side(context, id + "fp", L, [[-140, 240], [90, 210], [160, 340], [110, 610], [-40, 660], [-150, 520]], 180, 245, 18, "Forearm shield", "plate");
    stack(context, id + "fg", L, [[655, -186, 196, -186, 186, 70], [685, -176, 186, -177, 177, 66]], "Forearm trim", "gold");

    // Three-jaw claw: two outer claws and one opposing claw.
    cyl(context, id + "wj", m, [960, 1015, 1437], [960, 1060, 1325], 105, "Wrist rotator", "frame");
    stack(context, id + "hub", up(m, 960, 1062, 0), [[1235, -125, 125, -120, 120, 40], [1350, -135, 135, -130, 130, 45]], "Claw hub", "armor");
    claw(context, id + "c1", m, 875, [1150, 1262, 1245, 1150], "Front claw inner");
    claw(context, id + "c2", m, 1045, [1150, 1262, 1245, 1150], "Front claw outer");
    claw(context, id + "c3", m, 960, [974, 865, 880, 975], "Opposing claw");
}

function claw(context is Context, id is Id, m, x, f is array, name)
{
    const z = [1285, 1130, 970, 850];
    const w = [50, 46, 37, 10];
    for (var i = 0; i < 3; i += 1)
    {
        const a = [x, f[i], z[i]];
        const b = [x, f[i + 1], z[i + 1]];
        const len = sqrt((b[1] - a[1]) ^ 2 + (b[2] - a[2]) ^ 2);
        const c = min(10, w[i + 1] * 0.5);
        stack(context, id + ("k" ~ i), bone(m, a, b), [[-8, -w[i], w[i], -w[i], w[i], c], [len + 4, -w[i + 1], w[i + 1], -w[i + 1], w[i + 1], c]], name ~ " link " ~ (i + 1), i == 2 ? "gold" : "frame");
    }
    for (var i = 0; i < 2; i += 1)
        cyl(context, id + ("p" ~ i), m, [x - 62, f[i], z[i]], [x + 62, f[i], z[i]], 38 - 5 * i, name ~ " pin " ~ (i + 1), "frame");
}

function buildLeg(context is Context, id is Id, m)
{
    // Joint positions from cad/params/CL-05.yaml: thigh 1.00 m, shank 1.05 m, knee 0.45 m behind the hip.
    const hip = [550, 0, 2337];
    const kn = [580, -450, 1444];
    const an = [600, 100, 550];

    cyl(context, id + "hj", m, [280, 0, 2337], [810, 0, 2337], 180, "Hip joint", "frame");
    cyl(context, id + "hc", m, [800, 0, 2337], [846, 0, 2337], 112, "Hip pin", "gold");

    const T = bone(m, hip, kn);
    side(context, id + "tb", T, [[-95, 0], [95, 0], [95, 1000], [-95, 1000]], -95, 95, 0, "Thigh frame", "frame");
    stack(context, id + "ta", T, [[70, -170, 195, -190, 195, 70], [310, -205, 245, -265, 245, 95], [680, -175, 205, -200, 185, 75], [840, -135, 155, -140, 135, 50]], "Thigh armour", "armor");
    side(context, id + "tp", T, [[-170, 250], [110, 210], [180, 330], [130, 600], [-60, 680], [-180, 540]], 195, 275, 18, "Thigh side plate", "plate");
    stack(context, id + "tg", T, [[715, -176, 206, -197, 183, 72], [745, -168, 197, -186, 174, 68]], "Thigh trim", "gold");
    piston(context, id + "tc1", m, [470, 30, 1850], [490, 10, 1190], 44, "Inner knee actuator");
    piston(context, id + "tc2", m, [660, 30, 1850], [690, 10, 1190], 44, "Outer knee actuator");

    cyl(context, id + "kj", m, [375, -450, 1444], [785, -450, 1444], 150, "Knee joint", "frame");
    cyl(context, id + "kc", m, [350, -450, 1444], [810, -450, 1444], 90, "Knee pin", "gold");
    side(context, id + "kg", up(m, 580, -450, 1444), [[-95, 240], [-215, 205], [-325, 25], [-255, -185], [-135, -225], [-120, 0]], -155, 155, 26, "Knee guard", "plate");

    const S = bone(m, kn, an);
    side(context, id + "sb", S, [[-85, 0], [85, 0], [85, 1050], [-85, 1050]], -85, 85, 0, "Shank frame", "frame");
    stack(context, id + "sa", S, [[120, -150, 165, -165, 160, 55], [340, -200, 225, -225, 225, 85], [760, -155, 175, -155, 165, 65], [930, -125, 140, -120, 125, 45]], "Shank armour", "armor");
    side(context, id + "sr", S, [[130, 350], [255, 400], [225, 720], [185, 860], [110, 840]], -85, 95, 16, "Shank ridge", "plate");
    stack(context, id + "sg", S, [[790, -158, 178, -158, 167, 64], [818, -153, 172, -152, 160, 62]], "Shank trim", "gold");
    for (var i = 0; i < 4; i += 1)
        side(context, id + ("sv" ~ i), S, [[-170, 360 + 62 * i], [-250, 382 + 62 * i], [-246, 406 + 62 * i], [-170, 406 + 62 * i]], -95, 110, 0, "Shank vent " ~ (i + 1), "frame");

    // Raised ankle, two toes and a long heel spur (CL-05: heel tip 0.68 m behind the ankle).
    cyl(context, id + "aj", m, [430, 100, 550], [770, 100, 550], 122, "Ankle joint", "frame");
    cyl(context, id + "ac", m, [408, 100, 550], [792, 100, 550], 70, "Ankle pin", "gold");
    stack(context, id + "link", up(m, 600, 110, 0), [[200, -135, 135, -150, 190, 45], [440, -110, 110, -105, 125, 35]], "Ankle link", "armor");
    const G = up(m, 600, 100, 0);
    side(context, id + "hub", G, [[-210, 25], [290, 25], [290, 200], [180, 290], [-150, 290], [-210, 190]], -175, 175, 20, "Foot frame", "frame");
    side(context, id + "toe1", G, [[160, 0], [560, 0], [592, 55], [525, 150], [350, 235], [160, 262]], -265, -20, 22, "Inner toe", "armor");
    side(context, id + "toe2", G, [[160, 0], [560, 0], [592, 55], [525, 150], [350, 235], [160, 262]], 20, 265, 22, "Outer toe", "armor");
    side(context, id + "heel", G, [[-680, 0], [-130, 0], [-130, 240], [-320, 205], [-650, 85]], -150, 150, 20, "Heel spur", "plate");
}

// ---------------------------------------------------------------- back, cockpit, scale figure

function buildBack(context is Context, id is Id, showUav)
{
    const F = up(0, 0, 0, 0);
    stack(context, id + "pack", F, [[2560, -380, 380, -950, -470, 80], [2850, -480, 480, -1100, -570, 100], [3580, -460, 460, -1080, -590, 100], [3780, -340, 340, -930, -580, 70]], "Power pack", "armor");
    stack(context, id + "packb", F, [[2800, -482, 482, -1092, -590, 102], [2848, -490, 490, -1110, -590, 104]], "Power pack band", "plate");
    for (var i = 0; i < 7; i += 1)
        side(context, id + ("fin" ~ i), F, [[-1040, 2990], [-1150, 3020], [-1140, 3420], [-1040, 3450]], -252 + 80 * i, -228 + 80 * i, 0, "Cooling fin " ~ (i + 1), "frame");
    side(context, id + "pyl", F, [[-700, 3740], [-910, 3740], [-1420, 3978], [-1210, 3978]], -80, 80, 14, "Dock pylon", "frame");
    if (showUav) stack(context, id + "deck", F, [[4050, -330, 330, -1660, -1000, 100], [4090, -330, 330, -1660, -1000, 100]], "UAV dock deck", "plate");
    if (showUav) cyl(context, id + "ring", 0, [0, -1330, 4088], [0, -1330, 4096], 230, "Dock target", "gold");
    for (var m in [1, -1])
    {
        const k = m > 0 ? "L" : "R";
        cyl(context, id + ("acc" ~ k), m, [560, -850, 2870], [560, -850, 3470], 92, "Accumulator", "frame");
        cyl(context, id + ("ac1" ~ k), m, [560, -850, 2830], [560, -850, 2890], 100, "Accumulator lower cap", "gold");
        cyl(context, id + ("ac2" ~ k), m, [560, -850, 3450], [560, -850, 3510], 100, "Accumulator upper cap", "gold");
        cyl(context, id + ("exh" ~ k), m, [300, -780, 3700], [370, -860, 3960], 66, "Exhaust stack", "frame");
    }
    if (showUav)
    {
        const V = up(0, 0, -1330, 4090);
        stack(context, id + "ub", V, [[110, -90, 90, -160, 160, 30], [160, -115, 115, -180, 180, 40], [205, -80, 80, -130, 130, 30]], "UAV body", "armor");
        ball(context, id + "ueye", [0, -1160, 4210], 38, "UAV camera", "glow");
        var n = 0;
        for (var sx in [1, -1])
        {
            side(context, id + ("sk" ~ (sx + 1)), up(0, sx * 95, -1330, 4090), [[-150, 6], [150, 6], [100, 120], [70, 120], [95, 24], [-95, 24], [-70, 120], [-100, 120]], -8, 8, 0, "UAV skid", "frame");
            for (var sf in [1, -1])
            {
                const x = 212 * sx;
                const f = -1330 + 212 * sf;
                cyl(context, id + ("arm" ~ n), 0, [0, -1330, 4255], [x, f, 4255], 14, "UAV arm", "frame");
                cyl(context, id + ("mot" ~ n), 0, [x, f, 4235], [x, f, 4302], 26, "UAV motor", "frame");
                cyl(context, id + ("rot" ~ n), 0, [x, f, 4300], [x, f, 4306], 160, "UAV rotor disc", "rotor");
                n += 1;
            }
        }
    }
}

function buildCockpit(context is Context, id is Id, showPilot)
{
    // Seat and pilot are drawn about a local origin 100 mm forward and 150 mm up.
    const at = function(p)
        {
            return [p[0], p[1] + 100, p[2] + 150];
        };
    const F = up(0, 0, 100, 150);
    stack(context, id + "sb", F, [[2420, -200, 200, -310, 40, 40], [2690, -230, 230, -330, 60, 40]], "Seat base", "frame");
    stack(context, id + "sk", F, [[2680, -225, 225, -335, -255, 25], [3250, -235, 235, -345, -265, 25], [3540, -120, 120, -345, -265, 25]], "Seat back", "frame");
    for (var m in [1, -1])
    {
        const k = m > 0 ? "L" : "R";
        stack(context, id + ("con" ~ k), up(m, 0, 100, 150), [[2720, 260, 400, -60, 340, 25], [2800, 260, 420, -60, 360, 25]], "Side console", "frame");
        cyl(context, id + ("stk" ~ k), m, at([300, 250, 2790]), at([270, 260, 2975]), 19, "Control stick", "safety");
    }
    if (showPilot)
    {
        stack(context, id + "pt", F, [[2695, -165, 165, -250, -30, 50], [2950, -150, 150, -245, -40, 55], [3180, -215, 215, -250, -20, 70], [3250, -110, 110, -220, -60, 50]], "Pilot torso", "suit");
        cyl(context, id + "pn", 0, at([0, -135, 3230]), at([0, -125, 3320]), 55, "Pilot neck", "suit");
        ball(context, id + "ph", at([0, -115, 3400]), 122, "Pilot helmet", "helmet");
        stack(context, id + "pv", F, [[3370, -78, 78, -60, 12, 25], [3435, -78, 78, -60, 10, 25]], "Pilot visor", "frame");
        for (var m in [1, -1])
        {
            const k = m > 0 ? "L" : "R";
            cyl(context, id + ("pu" ~ k), m, at([222, -135, 3165]), at([290, 20, 2930]), 54, "Pilot upper arm", "suit");
            ball(context, id + ("pe" ~ k), at([290 * m, 20, 2930]), 52, tagOf(m) ~ "Pilot elbow", "suit");
            cyl(context, id + ("pf" ~ k), m, at([290, 20, 2930]), at([272, 250, 2945]), 43, "Pilot forearm", "suit");
            cyl(context, id + ("pth" ~ k), m, at([95, -130, 2775]), at([140, 250, 2890]), 76, "Pilot thigh", "suit");
            ball(context, id + ("pk" ~ k), at([140 * m, 250, 2890]), 74, tagOf(m) ~ "Pilot knee", "suit");
            cyl(context, id + ("ps" ~ k), m, at([140, 250, 2890]), at([140, 270, 2500]), 56, "Pilot shin", "suit");
        }
    }
}

function buildPerson(context is Context, id is Id)
{
    const x = -2150;
    const F = up(0, x, 0, 0);
    stack(context, id + "t", F, [[840, -150, 150, -90, 90, 40], [1100, -140, 140, -85, 85, 40], [1400, -205, 205, -95, 95, 50], [1470, -90, 90, -70, 70, 30]], "Scale figure torso (1.75 m)", "person");
    ball(context, id + "h", [x, 10, 1635], 115, "Scale figure head", "person");
    cyl(context, id + "n", 0, [x, 0, 1450], [x, 5, 1560], 50, "Scale figure neck", "person");
    for (var m in [1, -1])
    {
        const k = m > 0 ? "L" : "R";
        cyl(context, id + ("l" ~ k), 0, [x + 85 * m, 0, 0], [x + 80 * m, 0, 860], 68, "Scale figure leg", "person");
        cyl(context, id + ("a" ~ k), 0, [x + 265 * m, 20, 780], [x + 225 * m, 0, 1410], 46, "Scale figure arm", "person");
    }
}

// ---------------------------------------------------------------- feature

annotation { "Feature Type Name" : "Susanoo CL-06B" }
export const susanooCL06B = defineFeature(function(context is Context, id is Id, definition is map)
    precondition
    {
        annotation { "Name" : "Canopy opening" }
        isAngle(definition.canopyAngle, OPENING_BOUNDS);

        annotation { "Name" : "Escape hatch opening" }
        isAngle(definition.hatchAngle, OPENING_BOUNDS);

        annotation { "Name" : "Show pilot", "Default" : true }
        definition.showPilot is boolean;

        annotation { "Name" : "Show docked UAV", "Default" : true }
        definition.showUav is boolean;

        annotation { "Name" : "Show 1.75 m scale figure", "Default" : true }
        definition.showPerson is boolean;
    }
    {
        buildPod(context, id + "pod", definition.canopyAngle, definition.hatchAngle);
        buildArm(context, id + "armL", 1);
        buildArm(context, id + "armR", -1);
        buildLeg(context, id + "legL", 1);
        buildLeg(context, id + "legR", -1);
        buildBack(context, id + "back", definition.showUav);
        buildCockpit(context, id + "cockpit", definition.showPilot);

        // Placeholder mass roll-up, printed to the FeatureScript console.
        const all = evaluateQuery(context, solids(id));
        var mass = 0;
        var moment = vector(0, 0, 0);
        for (var b in all)
        {
            const kg = evVolume(context, { "entities" : b }) / (meter ^ 3) * ROLES[getAttribute(context, { "entity" : b, "name" : "susRole" })].rho;
            mass += kg;
            moment += evApproximateCentroid(context, { "entities" : b }) / meter * kg;
        }
        const cg = moment / mass;
        const ext = evBox3d(context, { "topology" : solids(id), "tight" : true });
        println("CL-06B parts " ~ size(all) ~ " | placeholder mass kg " ~ round(mass) ~ " | CG forward m " ~ (-cg[1]) ~ " height " ~ cg[2]
                ~ " | margin to heel m " ~ (0.58 - cg[1]) ~ " to toe m " ~ (0.66 + cg[1])
                ~ " | envelope m " ~ toString((ext.maxCorner - ext.minCorner) / meter));

        if (definition.showPerson)
            buildPerson(context, id + "person");
    }, { "canopyAngle" : 0 * degree, "hatchAngle" : 0 * degree, "showPilot" : true, "showUav" : true, "showPerson" : true });
