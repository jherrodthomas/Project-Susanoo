FeatureScript 3149;
import(path : "onshape/std/common.fs", version : "3149.0");

// Project Susanoo - CL-06C headless pod mecha with a roof drone bay (concept layout, placeholder geometry, not a design).
// CL-06B with the drone dock moved from a rear pylon into the pod roof, plus a kneeling pose, entry ladder, grab
// handles and emergency ladder. The back pack is the diesel-electric power pack from power-pack/POWER-PACK.md. Leg joint positions, hatch size and claw arms are still CL-05's.
// Millimetres. x = lateral, f = forward (world -Y), z = up. Lateral ranges are "outward positive";
// a frame's m (+1 pilot's left, -1 right) mirrors them. Densities are placeholders (kg/m^3).

const ROLES = {
        "armor" : { "c" : color(0.87, 0.88, 0.90), "rho" : 450 },
        "plate" : { "c" : color(0.13, 0.17, 0.40), "rho" : 700 },
        "frame" : { "c" : color(0.17, 0.18, 0.21), "rho" : 900 },
        "gold" : { "c" : color(0.86, 0.62, 0.18), "rho" : 900 },
        "glow" : { "c" : color(0.15, 0.85, 1.0), "rho" : 300 },
        "glass" : { "c" : color(0.35, 0.75, 0.95, 0.28), "rho" : 1200 },
        "safety" : { "c" : color(0.85, 0.12, 0.10), "rho" : 800 },
        "suit" : { "c" : color(0.95, 0.42, 0.08), "rho" : 1000 },
        "helmet" : { "c" : color(0.95, 0.95, 0.95), "rho" : 1000 },
        "steel" : { "c" : color(0.55, 0.42, 0.36), "rho" : 0 },
        "engine" : { "c" : color(0.78, 0.36, 0.16), "rho" : 0 },
        "battery" : { "c" : color(0.18, 0.50, 0.30), "rho" : 0 },
        "power" : { "c" : color(0.22, 0.42, 0.75), "rho" : 0 },
        "backup" : { "c" : color(0.45, 0.32, 0.62), "rho" : 0 },
        "fuel" : { "c" : color(0.72, 0.18, 0.20), "rho" : 0 },
        "cooling" : { "c" : color(0.42, 0.50, 0.58), "rho" : 0 },
        "person" : { "c" : color(0.60, 0.63, 0.68), "rho" : 0 }
    };

const OPENING_BOUNDS = { (degree) : [0, 0, 120] } as AngleBoundSpec;
const KNEEL_BOUNDS = { (millimeter) : [0, 0, 1387] } as LengthBoundSpec;

// Pod sections [z, xIn, xOut, yBack, yFront, corner]: outer skin, rim skin, cockpit cavity.
const POD = [[2420, -430, 430, -480, 420, 120], [2780, -600, 600, -600, 720, 190], [3350, -680, 680, -640, 800, 220], [3800, -600, 600, -620, 560, 200], [4080, -400, 400, -520, 200, 150]];
const POD_RIM = [[2420, -452, 452, -502, 442, 125], [2780, -622, 622, -622, 744, 195], [3350, -702, 702, -662, 824, 225], [3800, -622, 622, -642, 584, 205], [4080, -422, 422, -542, 224, 155]];
const POD_CAVITY = [[2490, -370, 370, -420, 370, 100], [2780, -535, 535, -535, 650, 170], [3350, -615, 615, -575, 730, 200], [3790, -537, 537, -560, 505, 180], [4020, -350, 350, -460, 170, 130]];

// Leg joints [f, z] standing, from cad/params/CL-05.yaml.
const HIP = [0, 2337];
const KNEE = [-450, 1444];
const ANKLE = [100, 550];

// Drone bay: deck top height and centre, shared with the SUS-A1 feature's "Place on suit" option.
const BAY_Z = 4100;
const BAY_F = -85;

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
    setAttribute(context, { "entities" : q, "name" : "susLabel", "attribute" : name });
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

// Side profile [[y, t], ...] extruded across the limb from lateral a to b.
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

function group(id is Id, keys is array)
{
    var q = [];
    for (var k in keys)
        q = append(q, solids(id + k));
    return qUnion(q);
}

// Turn in the side plane about [f, z] by a (forward towards up), then move by [df, dz].
function swing(c, a, d)
{
    return transform(P(0, d[0], d[1])) * rotationAround(line(P(0, c[0], c[1]), vector(-1, 0, 0)), a);
}

function swingPoint(p, c, a, d)
{
    const f = p[1] - c[0];
    const z = p[2] - c[1];
    return [p[0], c[0] + f * cos(a) - z * sin(a) + d[0], c[1] + f * sin(a) + z * cos(a) + d[1]];
}

function heading(a, b)
{
    return atan2(b[1] - a[1], b[0] - a[0]);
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

    // Roof drone bay: the deck sits in a recess behind an armoured collar, where a head would be.
    stack(context, id + "brow", F, [[4015, -425, 425, -550, 315, 150], [BAY_Z - 12, -435, 435, -570, 400, 160]], "Roof bay base", "armor");
    stack(context, id + "browg", F, [[4058, -438, 438, -573, 382, 160], [4074, -442, 442, -577, 396, 163]], "Roof trim", "gold");
    stack(context, id + "strip", F, [[4022, -200, 200, 250, 345, 20], [4050, -210, 210, 270, 378, 20]], "Sensor strip", "glow");
    stack(context, id + "collar", F, [[BAY_Z - 12, -435, 435, -570, 400, 160], [BAY_Z + 68, -385, 385, -525, 330, 140]], "Drone bay collar", "armor");
    stack(context, id + "well", F, [[BAY_Z - 20, -338, 338, BAY_F - 338, BAY_F + 338, 102], [BAY_Z + 90, -338, 338, BAY_F - 338, BAY_F + 338, 102]], "well", "frame");
    side(context, id + "slot", F, [[-640, BAY_Z + 45], [-380, BAY_Z + 45], [-380, BAY_Z + 90], [-640, BAY_Z + 90]], -50, 50, 0, "slot", "frame");
    opBoolean(context, id + "wellb", { "tools" : solids(id + "slot"), "targets" : solids(id + "collar"), "operationType" : BooleanOperationType.SUBTRACTION });
    stack(context, id + "well2", F, [[BAY_Z - 12, -338, 338, BAY_F - 338, BAY_F + 338, 102], [BAY_Z + 90, -338, 338, BAY_F - 338, BAY_F + 338, 102]], "well", "frame");
    opDeleteBodies(context, id + "welld", { "entities" : solids(id + "well") });
    opBoolean(context, id + "wellc", { "tools" : solids(id + "well2"), "targets" : solids(id + "collar"), "operationType" : BooleanOperationType.SUBTRACTION });

    for (var m in [1, -1])
    {
        const k = m > 0 ? "L" : "R";
        const S = up(m, 0, 0, 0);
        // Low rails: they replace the tall roll bars, which would stand in the drone's landing path.
        cyl(context, id + ("rb1" ~ k), m, [420, 150, BAY_Z], [405, 110, BAY_Z + 78], 20, "Roof rail front post", "gold");
        cyl(context, id + ("rb2" ~ k), m, [405, 110, BAY_Z + 78], [405, -320, BAY_Z + 78], 20, "Roof rail", "gold");
        cyl(context, id + ("rb3" ~ k), m, [405, -320, BAY_Z + 78], [420, -360, BAY_Z], 20, "Roof rail rear post", "gold");
        stack(context, id + ("light" ~ k), S, [[BAY_Z + 14, 110, 250, 340, 386, 8], [BAY_Z + 32, 110, 250, 330, 370, 8]], "Bay light", "glow");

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

function buildArm(context is Context, id is Id, m, stowed)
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

    // Stowed: upper arm 20 degrees below level, forearm folded up at 55 degrees, so kneeling keeps the claws off the ground.
    if (stowed)
    {
        const s = [sh[1], sh[2]];
        const e = [el[1], el[2]];
        const a = -20 * degree - heading(s, e);
        const e2 = swingPoint(el, s, a, [0, 0]);
        opTransform(context, id + "stu", { "bodies" : group(id, ["ub", "ua", "up", "uc", "ej", "ec"]), "transform" : swing(s, a, [0, 0]) });
        opTransform(context, id + "stf", { "bodies" : group(id, ["fa", "fp", "fg", "wj", "hub", "c1", "c2", "c3"]),
                    "transform" : swing(e, 55 * degree - heading(e, [wr[1], wr[2]]), [e2[1] - e[0], e2[2] - e[1]]) });
    }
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

const THIGH = ["hj", "hc", "tb", "ta", "tp", "tg", "kj", "kc"];
const SHANK = ["kg", "sb", "sa", "sr", "sg", "sv0", "sv1", "sv2", "sv3"];
const FOOT = ["aj", "ac", "link", "hub", "toe1", "toe2", "heel"];

// Leg built standing, then folded about its joints so the hip drops by `drop` with the foot planted.
function buildLeg(context is Context, id is Id, m, drop)
{
    const hip = [550, HIP[0], HIP[1]];
    const kn = [580, KNEE[0], KNEE[1]];
    const an = [600, ANKLE[0], ANKLE[1]];

    cyl(context, id + "hj", m, [280, 0, 2337], [810, 0, 2337], 180, "Hip joint", "frame");
    cyl(context, id + "hc", m, [800, 0, 2337], [846, 0, 2337], 112, "Hip pin", "gold");

    const T = bone(m, hip, kn);
    side(context, id + "tb", T, [[-95, 0], [95, 0], [95, 1000], [-95, 1000]], -95, 95, 0, "Thigh frame", "frame");
    stack(context, id + "ta", T, [[70, -160, 195, -95, 195, 45], [310, -165, 245, -175, 245, 80], [680, -165, 205, -195, 185, 75], [840, -135, 155, -140, 135, 50]], "Thigh armour", "armor");
    side(context, id + "tp", T, [[-170, 250], [110, 210], [180, 330], [130, 600], [-60, 680], [-180, 540]], 195, 275, 18, "Thigh side plate", "plate");
    stack(context, id + "tg", T, [[715, -176, 206, -197, 183, 72], [745, -168, 197, -186, 174, 68]], "Thigh trim", "gold");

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

    // Two-link solution with the knee behind the hip (reverse-jointed).
    const l1 = sqrt((KNEE[0] - HIP[0]) ^ 2 + (KNEE[1] - HIP[1]) ^ 2);
    const l2 = sqrt((ANKLE[0] - KNEE[0]) ^ 2 + (ANKLE[1] - KNEE[1]) ^ 2);
    const h2 = [HIP[0], HIP[1] - drop];
    const d = sqrt((ANKLE[0] - h2[0]) ^ 2 + (ANKLE[1] - h2[1]) ^ 2);
    const th = heading(h2, ANKLE) - acos((l1 ^ 2 + d ^ 2 - l2 ^ 2) / (2 * l1 * d));
    const k2 = [h2[0] + l1 * cos(th), h2[1] + l1 * sin(th)];
    const a1 = th - heading(HIP, KNEE);
    const a2 = heading(k2, ANKLE) - heading(KNEE, ANKLE);
    const d2 = [k2[0] - KNEE[0], k2[1] - KNEE[1]];
    if (drop > 0)
    {
        opTransform(context, id + "kt", { "bodies" : group(id, THIGH), "transform" : swing(HIP, a1, [0, -drop]) });
        opTransform(context, id + "ks", { "bodies" : group(id, SHANK), "transform" : swing(KNEE, a2, d2) });
    }
    piston(context, id + "tc1", m, swingPoint([470, 30, 1850], HIP, a1, [0, -drop]), swingPoint([490, 10, 1190], KNEE, a2, d2), 44, "Inner knee actuator");
    piston(context, id + "tc2", m, swingPoint([660, 30, 1850], HIP, a1, [0, -drop]), swingPoint([690, 10, 1190], KNEE, a2, d2), 44, "Outer knee actuator");
}

// ---------------------------------------------------------------- back, access, cockpit, scale figure

// Give a group of bodies a budgeted mass (shared by volume) instead of volume times a placeholder density.
function weigh(context is Context, bodies is Query, kg)
{
    const v = evVolume(context, { "entities" : bodies });
    for (var b in evaluateQuery(context, bodies))
        setAttribute(context, { "entities" : b, "name" : "susKg", "attribute" : kg * evVolume(context, { "entities" : b }) / v });
}

// Box given as ranges: x left-positive, f, z.
function brick(context is Context, id is Id, x is array, f is array, z is array, name, role)
{
    fCuboid(context, id, { "corner1" : P(x[0], f[0], z[0]), "corner2" : P(x[1], f[1], z[1]) });
    finish(context, id, name, role);
}

// Round pipe along a polyline, with slightly larger elbows, as one body.
function pipe(context is Context, id is Id, m, pts is array, r, name, role)
{
    const s = m == 0 ? 1 : m;
    for (var i = 0; i < size(pts) - 1; i += 1)
    {
        cyl(context, id + ("c" ~ i), m, pts[i], pts[i + 1], r, name, role);
        if (i > 0)
            opSphere(context, id + ("e" ~ i), { "center" : P(pts[i][0] * s, pts[i][1], pts[i][2]), "radius" : r * 1.04 * millimeter });
    }
    if (size(pts) > 2)
        opBoolean(context, id + "u", { "tools" : solids(id), "operationType" : BooleanOperationType.UNION });
    finish(context, id, tagOf(m) ~ name, role);
}

function cut(context is Context, id is Id, tools is Query, targets is Query, keep is boolean)
{
    opBoolean(context, id, { "tools" : tools, "targets" : targets, "operationType" : BooleanOperationType.SUBTRACTION, "keepTools" : keep });
}

// Diesel-electric power pack from power-pack/POWER-PACK.md section 6. Block sizes, places and masses are concept estimates.
// Every pack part carries a budgeted mass; parts not weighed below are inside the housing's 117 kg (shell 95, cables and hoses 22).
function buildBack(context is Context, id is Id, seeInside)
{
    const F = up(0, 0, 0, 0);

    // Housing: 25 mm skin, open towards the pod and trimmed to the pod wall.
    stack(context, id + "pack", F, [[2560, -470, 470, -1240, -300, 50], [2640, -490, 490, -1285, -300, 60], [3640, -490, 490, -1285, -300, 60], [3800, -360, 360, -1130, -300, 70]], "Power pack housing", "armor");
    stack(context, id + "in", F, [[2585, -451, 451, -1229, -290, 40], [2640, -465, 465, -1260, -290, 45], [3636, -465, 465, -1260, -290, 45], [3775, -352, 352, -1129, -290, 55]], "in", "frame");
    stack(context, id + "band", F, [[2978, -493, 493, -1288, -300, 61], [3000, -493, 493, -1288, -300, 61]], "Power pack trim band", "plate");
    cut(context, id + "b0", solids(id + "pack"), solids(id + "band"), true);
    cut(context, id + "b1", solids(id + "in"), solids(id + "pack"), false);
    stack(context, id + "pod", F, POD, "pod", "frame");
    cut(context, id + "b2", solids(id + "pod"), qUnion([solids(id + "pack"), solids(id + "band")]), false);
    const shell = solids(id + "pack");

    // Openings: radiator outlet, left inlet, top inlet, low battery vent.
    brick(context, id + "o1", [-225, 225], [-1300, -1250], [3010, 3510], "o", "frame");
    brick(context, id + "o2", [460, 500], [-815, -685], [3030, 3610], "o", "frame");
    brick(context, id + "o3", [-250, 250], [-1045, -705], [3760, 3810], "o", "frame");
    brick(context, id + "o4", [-45, 45], [-1290, -1250], [2646, 2662], "o", "frame");
    cut(context, id + "ob", group(id, ["o1", "o2", "o3", "o4"]), shell, false);

    // Top hatch with eight slots.
    stack(context, id + "cap", F, [[3800, -298, 298, -1075, -681, 40], [3865, -250, 250, -1056, -690, 35]], "Power pack top hatch", "plate");
    for (var i = 0; i < 8; i += 1)
        brick(context, id + ("slot" ~ i), [-235, 235], [-1044 + 44 * i, -1010 + 44 * i], [3790, 3870], "slot", "frame");
    cut(context, id + "slotb", group(id, ["slot0", "slot1", "slot2", "slot3", "slot4", "slot5", "slot6", "slot7"]), solids(id + "cap"), false);

    for (var i = 0; i < 11; i += 1)
        brick(context, id + ("lv" ~ i), [-228, 228], [-1315, -1285], [3018 + 46 * i, 3034 + 46 * i], "Radiator louvre " ~ (i + 1), "frame");
    for (var i = 0; i < 12; i += 1)
        brick(context, id + ("li" ~ i), [465, 497], [-815, -685], [3041 + 48 * i, 3051 + 48 * i], "Left inlet louvre " ~ (i + 1), "frame");

    // Rear door seam, battery vent and service points.
    brick(context, id + "ds1", [294, 298], [-1287, -1285], [2650, 2962], "Battery door seam", "frame");
    brick(context, id + "ds2", [-298, -294], [-1287, -1285], [2650, 2962], "Battery door seam", "frame");
    brick(context, id + "ds3", [-294, 294], [-1287, -1285], [2958, 2962], "Battery door seam", "frame");
    brick(context, id + "vent", [-55, 55], [-1297, -1285], [2664, 2676], "Battery vent hood", "frame");
    cyl(context, id + "fill", 0, [-330, -1285, 3400], [-330, -1312, 3400], 48, "Fuel filler cap", "gold");
    cyl(context, id + "neck", 0, [-330, -1130, 3400], [-330, -1285, 3400], 25, "Fuel filler neck", "fuel");
    cyl(context, id + "chg", 0, [-370, -1285, 2700], [-370, -1305, 2700], 42, "Charge socket", "power");
    brick(context, id + "dis", [490, 505], [-790, -730], [2760, 2840], "Main disconnect", "safety");
    cyl(context, id + "drain", 0, [-435, -1212, 2545], [-435, -1212, 2978], 8, "Drip deck drain", "frame");

    // Lower bay.
    brick(context, id + "bat", [-290, 290], [-1230, -680], [2610, 2970], "Battery box (6 modules, 15 kWh)", "battery");
    brick(context, id + "pe", [305, 455], [-1200, -700], [2640, 2940], "Power electronics", "power");
    brick(context, id + "pel", [290, 305], [-960, -920], [2790, 2810], "Battery link", "frame");
    brick(context, id + "aux", [-455, -305], [-1200, -700], [2640, 2940], "24 V backup and cooling pumps", "backup");
    brick(context, id + "deck", [-455, 455], [-1215, -675], [2978, 2990], "Drip deck", "cooling");

    // Upper bay. The engine fills its published envelope: sump, block and head.
    brick(context, id + "eng" + "a", [-120, 270], [-1080, -790], [3000, 3095], "e", "engine");
    brick(context, id + "eng" + "b", [-165, 316], [-1125, -740], [3095, 3430], "e", "engine");
    brick(context, id + "eng" + "c", [-165, 290], [-1070, -780], [3430, 3595], "e", "engine");
    opBoolean(context, id + "eng" + "u", { "tools" : solids(id + "eng"), "operationType" : BooleanOperationType.UNION });
    finish(context, id + "eng", "Diesel engine (18.5 kW)", "engine");
    cyl(context, id + "gen", 0, [316, -935, 3285], [436, -935, 3285], 135, "Generator and coupling", "gold");
    brick(context, id + "tank", [-455, -205], [-1130, -690], [3000, 3520], "Fuel tank (46 L usable)", "fuel");
    brick(context, id + "blk", [-200, -180], [-1135, -680], [2995, 3540], "Tank bulkhead", "cooling");
    brick(context, id + "rad", [-225, 225], [-1255, -1145], [3010, 3510], "Radiator and fans", "cooling");
    brick(context, id + "hdr", [-150, 150], [-1000, -760], [3625, 3745], "Coolant header tank", "cooling");
    brick(context, id + "fire", [-440, 440], [-670, -645], [2600, 3640], "Pod fire barrier", "plate");

    // Side cylinders: left exhaust silencer in a heat shield, right engine air cleaner.
    for (var m in [1, -1])
    {
        const k = m > 0 ? "L" : "R";
        const n = m > 0 ? "silencer" : "air cleaner";
        cyl(context, id + ("cy" ~ k), m, [610, -950, 2890], [610, -950, 3450], 100, m > 0 ? "Silencer heat shield" : "Air cleaner shell", "frame");
        cyl(context, id + ("ch" ~ k), m, [610, -950, 2890], [610, -950, 3450], 92, "h", "frame");
        cut(context, id + ("cb" ~ k), solids(id + ("ch" ~ k)), solids(id + ("cy" ~ k)), false);
        cyl(context, id + ("el" ~ k), m, [610, -950, 2890], [610, -950, 3450], m > 0 ? 75 : 70, m > 0 ? "Exhaust silencer" : "Engine air filter", m > 0 ? "steel" : "cooling");
        cyl(context, id + ("c1" ~ k), m, [610, -950, 2830], [610, -950, 2890], 108, "Lower cap, " ~ n, "gold");
        cyl(context, id + ("c2" ~ k), m, [610, -950, 3450], [610, -950, 3510], 108, "Upper cap, " ~ n, "gold");
        // Two brackets to the housing on each side.
        const b = [["br1", -985, -915, 2935, 2975], ["br2", -985, -915, 3360, 3400]];
        for (var q in b)
        {
            brick(context, id + (q[0] ~ k), m > 0 ? [490, 575] : [-575, -490], [q[1], q[2]], [q[3], q[4]], tagOf(m) ~ "Cylinder bracket", "frame");
            cyl(context, id + (q[0] ~ "t" ~ k), m, [610, -950, 2880], [610, -950, 3460], 100, "t", "frame");
            cut(context, id + (q[0] ~ "b" ~ k), solids(id + (q[0] ~ "t" ~ k)), solids(id + (q[0] ~ k)), false);
        }
    }
    for (var i = 0; i < 5; i += 1)
        brick(context, id + ("as" ~ i), [-720, -685], [-990, -910], [2905 + 22 * i, 2915 + 22 * i], "s", "frame");
    cut(context, id + "asb", group(id, ["as0", "as1", "as2", "as3", "as4"]), solids(id + "cyR"), false);

    // Exhaust: out of the engine rear, round behind the generator in a heat sleeve, through the left wall, then straight back from the silencer.
    pipe(context, id + "ex1", 1, [[280, -1125, 3300], [280, -1175, 3300], [535, -1175, 3300], [598, -1000, 3300]], 25, "Exhaust pipe to silencer", "steel");
    pipe(context, id + "ex2", 1, [[609, -1015, 3400], [640, -1340, 3400]], 25, "Exhaust outlet", "steel");
    pipe(context, id + "es", 1, [[280, -1127, 3300], [280, -1175, 3300], [500, -1175, 3300]], 40, "Exhaust pipe heat sleeve", "frame");
    pipe(context, id + "et", 1, [[280, -1120, 3300], [280, -1175, 3300], [510, -1175, 3300]], 34, "t", "frame");
    cut(context, id + "esw", solids(id + "es"), shell, true);
    cut(context, id + "esb", solids(id + "et"), solids(id + "es"), false);
    cut(context, id + "exb", solids(id + "elL"), group(id, ["ex1", "ex2"]), true);
    cyl(context, id + "bore", 1, [632.4, -1260, 3400], [641, -1350, 3400], 20, "bore", "frame");
    cut(context, id + "exc", solids(id + "bore"), solids(id + "ex2"), false);
    // Engine air: from the right cylinder over the tank.
    pipe(context, id + "air", -1, [[610, -950, 3510], [610, -950, 3555], [165, -950, 3555]], 30, "Engine air pipe", "frame");
    cut(context, id + "pb", group(id, ["ex1", "ex2", "air", "neck", "drain"]), qUnion([shell, solids(id + "cyL"), solids(id + "blk")]), true);

    // Power cables outside the pod: left and right routes to the legs and to the shoulders.
    for (var m in [1, -1])
    {
        const k = m > 0 ? "L" : "R";
        pipe(context, id + ("cl" ~ k), m, [[380, -700, 2560], [380, -700, 2470], [330, -540, 2385], [250, -392, 2385]], 18, "Leg power cable", "frame");
        pipe(context, id + ("ca" ~ k), m, [[503, -660, 2895], [690, -440, 2895], [690, -167, 2870]], 16, "Arm power cable", "frame");
    }

    const zero = qSubtraction(solids(id), group(id, ["pack", "bat", "pe", "aux", "deck", "eng", "gen", "tank", "blk", "rad", "hdr", "fire", "elL", "elR"]));
    weigh(context, zero, 0);
    for (var w in [["pack", 117], ["bat", 210], ["pe", 32], ["aux", 20], ["deck", 8], ["eng", 106], ["gen", 20], ["blk", 4], ["tank", 48], ["rad", 24], ["hdr", 5], ["fire", 18], ["elL", 16], ["elR", 9]])
        weigh(context, solids(id + w[0]), w[1]);
    if (seeInside)
        setProperty(context, { "entities" : group(id, ["pack", "cyL", "cyR"]), "propertyType" : PropertyType.APPEARANCE, "value" : color(0.80, 0.85, 0.92, 0.18) });
    setAttribute(context, { "entities" : solids(id), "name" : "susPack", "attribute" : true });
}

// Entry ladder on the chin, grab handles beside the canopy, emergency ladder on the right. `ground` is the ground
// height in the standing suit's frame (the kneeling drop).
function buildAccess(context is Context, id is Id, ladder, escape, ground)
{
    for (var m in [1, -1])
    {
        const k = m > 0 ? "L" : "R";
        cyl(context, id + ("h" ~ k), m, [640, 905, 3040], [640, 905, 3400], 17, "Entry handle", "gold");
        cyl(context, id + ("h1" ~ k), m, [640, 790, 3062], [640, 905, 3062], 13, "Entry handle lower mount", "gold");
        cyl(context, id + ("h2" ~ k), m, [640, 780, 3378], [640, 905, 3378], 13, "Entry handle upper mount", "gold");
    }
    if (ladder)
    {
        const top = [815, 2850];
        const foot = [1365, ground + 25];
        const n = ceil((2866 - ground) / 380);
        for (var m in [1, -1])
            cyl(context, id + ("rail" ~ (m + 1)), m, [290, top[0], top[1]], [290, foot[0], foot[1]], 20, "Entry ladder rail", "frame");
        for (var i = 1; i < n; i += 1)
        {
            const z = ground + (2866 - ground) * i / n;
            const f = foot[0] + (top[0] - foot[0]) * (z - foot[1]) / (top[1] - foot[1]);
            stack(context, id + ("tread" ~ i), up(0, 0, 0, 0), [[z - 25, -275, 275, f - 45, f + 45, 8], [z, -275, 275, f - 45, f + 45, 8]], "Entry ladder tread " ~ i, "gold");
        }
    }
    else
        side(context, id + "fold", up(0, 0, 0, 0), [[815, 2850], [880, 2830], [640, 2480], [580, 2500]], -290, 290, 6, "Entry ladder (folded)", "frame");
    if (escape)
    {
        cyl(context, id + "davit", -1, [560, -540, 3780], [1190, -540, 3960], 28, "Escape ladder davit", "safety");
        for (var i = 0; i < 2; i += 1)
            cyl(context, id + ("rope" ~ i), -1, [1190, -640 + 200 * i, 3950], [1190, -640 + 200 * i, ground + 250], 9, "Escape ladder rope", "frame");
        for (var i = 0; i < floor((3700 - ground) / 300); i += 1)
            cyl(context, id + ("rung" ~ i), -1, [1190, -650, ground + 250 + 300 * i], [1190, -430, ground + 250 + 300 * i], 14, "Escape ladder rung", "safety");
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

// Placeholder mass properties of a link: [mass kg, centre of mass [f, left, z] m, pitch, roll, yaw inertia kg m^2].
function linkMass(context is Context, bodies is Query)
{
    var mass = 0;
    var first = vector(0, 0, 0);
    var second = vector(0, 0, 0);
    for (var b in evaluateQuery(context, bodies))
    {
        const budget = getAttribute(context, { "entity" : b, "name" : "susKg" });
        const kg = budget != undefined ? budget : evVolume(context, { "entities" : b }) / (meter ^ 3) * ROLES[getAttribute(context, { "entity" : b, "name" : "susRole" })].rho;
        const w = evApproximateCentroid(context, { "entities" : b }) / meter;
        const c = vector(-w[1], w[0], w[2]);
        const e = evBox3d(context, { "topology" : b, "tight" : false });
        const s = (e.maxCorner - e.minCorner) / meter;
        const own = vector(s[1] ^ 2, s[0] ^ 2, s[2] ^ 2) / 12;
        mass += kg;
        first += c * kg;
        for (var i = 0; i < 3; i += 1)
            second[i] += kg * (c[i] ^ 2 + own[i]);
    }
    const g = first / mass;
    const v = [second[0] - mass * g[0] ^ 2, second[1] - mass * g[1] ^ 2, second[2] - mass * g[2] ^ 2];
    const r3 = function(q)
        {
            return round(q * 1000) / 1000;
        };
    return toString([r3(mass), r3(g[0]), r3(g[1]), r3(g[2]), r3(v[0] + v[2]), r3(v[1] + v[2]), r3(v[0] + v[1])]);
}

// ---------------------------------------------------------------- feature

annotation { "Feature Type Name" : "Susanoo CL-06C" }
export const susanooCL06C = defineFeature(function(context is Context, id is Id, definition is map)
    precondition
    {
        annotation { "Name" : "Canopy opening" }
        isAngle(definition.canopyAngle, OPENING_BOUNDS);

        annotation { "Name" : "Escape hatch opening" }
        isAngle(definition.hatchAngle, OPENING_BOUNDS);

        annotation { "Name" : "Kneel (hip drop)" }
        isLength(definition.kneel, KNEEL_BOUNDS);

        annotation { "Name" : "Arms stowed" }
        definition.stowArms is boolean;

        annotation { "Name" : "Entry ladder down" }
        definition.ladder is boolean;

        annotation { "Name" : "Escape ladder down" }
        definition.escape is boolean;

        annotation { "Name" : "Show pilot", "Default" : true }
        definition.showPilot is boolean;

        annotation { "Name" : "Show 1.75 m scale figure", "Default" : true }
        definition.showPerson is boolean;

        annotation { "Name" : "See inside the power pack" }
        definition.seePack is boolean;
    }
    {
        const drop = definition.kneel / millimeter;
        buildPod(context, id + "pod", definition.canopyAngle, definition.hatchAngle);
        buildArm(context, id + "armL", 1, definition.stowArms);
        buildArm(context, id + "armR", -1, definition.stowArms);
        buildBack(context, id + "back", definition.seePack);
        buildAccess(context, id + "access", definition.ladder, definition.escape, drop);
        buildCockpit(context, id + "cockpit", definition.showPilot);
        const torso = group(id, ["pod", "armL", "armR", "back", "access", "cockpit"]);
        if (drop > 0)
            opTransform(context, id + "lower", { "bodies" : torso, "transform" : transform(P(0, 0, -drop)) });
        buildLeg(context, id + "legL", 1, drop);
        buildLeg(context, id + "legR", -1, drop);

        // Placeholder mass roll-up, printed to the FeatureScript console; the link rows feed the walking simulation.
        const all = evaluateQuery(context, solids(id));
        const ext = evBox3d(context, { "topology" : solids(id), "tight" : true });
        println("CL-06C parts " ~ size(all) ~ " | envelope m " ~ toString((ext.maxCorner - ext.minCorner) / meter) ~ " | lowest m " ~ (ext.minCorner[2] / meter));
        println("TOTAL " ~ linkMass(context, solids(id)));
        println("PACK " ~ linkMass(context, solids(id + "back")));
        println("TORSO " ~ linkMass(context, torso));
        println("THIGH_L " ~ linkMass(context, qUnion([group(id + "legL", THIGH), solids(id + "legL" + "tc1" + "b"), solids(id + "legL" + "tc2" + "b")])));
        println("SHANK_L " ~ linkMass(context, qUnion([group(id + "legL", SHANK), solids(id + "legL" + "tc1" + "r"), solids(id + "legL" + "tc2" + "r")])));
        println("FOOT_L " ~ linkMass(context, group(id + "legL", FOOT)));

        if (definition.showPerson)
            buildPerson(context, id + "person");
    }, { "canopyAngle" : 0 * degree, "hatchAngle" : 0 * degree, "kneel" : 0 * millimeter, "stowArms" : false, "ladder" : false, "escape" : false,
            "showPilot" : true, "showPerson" : true, "seePack" : false });
