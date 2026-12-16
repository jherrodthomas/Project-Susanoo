FeatureScript 3149;
import(path : "onshape/std/common.fs", version : "3149.0");

// Project Susanoo - CL-06 piloted mecha suit (concept layout, placeholder geometry, not a design).
// All numbers are millimetres. Local convention: x = lateral, f = forward (world -Y), z = up.
// Lateral ranges are written "outward positive"; a frame's m (+1 pilot's left, -1 right) mirrors them.

// Appearance and rough effective density (kg/m^3) per part class. Densities are placeholders.
const ROLES = {
        "armor" : { "c" : color(0.87, 0.88, 0.90), "rho" : 450 },
        "plate" : { "c" : color(0.13, 0.17, 0.40), "rho" : 700 },
        "frame" : { "c" : color(0.17, 0.18, 0.21), "rho" : 900 },
        "gold" : { "c" : color(0.86, 0.62, 0.18), "rho" : 900 },
        "glow" : { "c" : color(0.15, 0.85, 1.0), "rho" : 300 },
        "glass" : { "c" : color(0.35, 0.75, 0.95, 0.30), "rho" : 1200 },
        "rotor" : { "c" : color(0.35, 0.75, 0.95, 0.35), "rho" : 50 },
        "safety" : { "c" : color(0.85, 0.12, 0.10), "rho" : 800 },
        "suit" : { "c" : color(0.95, 0.42, 0.08), "rho" : 1000 },
        "helmet" : { "c" : color(0.95, 0.95, 0.95), "rho" : 1000 },
        "person" : { "c" : color(0.60, 0.63, 0.68), "rho" : 0 }
    };

const CANOPY_BOUNDS = { (degree) : [0, 0, 80] } as AngleBoundSpec;

// ---------------------------------------------------------------- helpers

function P(x, f, z)
{
    return vector(x, -f, z) * millimeter;
}

function finish(context is Context, id is Id, name, role)
{
    const q = qBodyType(qCreatedBy(id, EntityType.BODY), BodyType.SOLID);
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
    var solids = [];
    for (var i = 0; i < size(secs) - 1; i += 1)
    {
        opLoft(context, id + ("l" ~ i), { "profileSubqueries" : [regs[i], regs[i + 1]] });
        solids = append(solids, qCreatedBy(id + ("l" ~ i), EntityType.BODY));
    }
    if (size(solids) > 1)
        opBoolean(context, id + "u", { "tools" : qUnion(solids), "operationType" : BooleanOperationType.UNION });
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

// Cylinder barrel plus rod between two pin points.
function piston(context is Context, id is Id, m, a, b, r, name)
{
    const mid = [a[0] + (b[0] - a[0]) * 0.58, a[1] + (b[1] - a[1]) * 0.58, a[2] + (b[2] - a[2]) * 0.58];
    cyl(context, id + "b", m, a, mid, r, name ~ " barrel", "frame");
    cyl(context, id + "r", m, mid, b, r * 0.55, name ~ " rod", "gold");
}

// ---------------------------------------------------------------- modules

function buildTorso(context is Context, id is Id, canopyAngle)
{
    const F = up(0, 0, 0, 0);

    stack(context, id + "pelvis", F, [[1900, -210, 210, -190, 190, 60], [2060, -330, 330, -250, 250, 80], [2260, -330, 330, -260, 250, 80]], "Pelvis frame", "frame");
    front(context, id + "cod", 0, [[-130, 2290], [130, 2290], [150, 2120], [70, 1820], [0, 1760], [-70, 1820], [-150, 2120]], 240, 330, 22, "Pelvis shield", "armor");
    front(context, id + "codg", 0, [[0, 2210], [55, 2110], [0, 1970], [-55, 2110]], 328, 350, 5, "Pelvis emblem", "gold");
    front(context, id + "rear", 0, [[-190, 2290], [190, 2290], [230, 2080], [130, 1850], [-130, 1850], [-230, 2080]], -330, -250, 22, "Rear skirt plate", "armor");

    stack(context, id + "waist", F, [[2240, -250, 250, -210, 200, 80], [2440, -280, 280, -230, 220, 90]], "Waist core", "frame");
    for (var i = 0; i < 3; i += 1)
        stack(context, id + ("rib" ~ i), F, [[2272 + i * 54, -300 - 8 * i, 300 + 8 * i, -245, 238 + 6 * i, 95], [2310 + i * 54, -304 - 8 * i, 304 + 8 * i, -248, 242 + 6 * i, 95]], "Waist segment", "frame");

    // Cockpit tub, canopy and canopy rim are all cut from the same shell so they sit flush.
    const outer = [[2420, -460, 460, -380, 380, 110], [2800, -520, 520, -430, 560, 170], [3300, -600, 600, -450, 600, 190], [3720, -500, 500, -420, 360, 150]];
    const inner = [[2490, -410, 410, -320, 340, 90], [2800, -460, 460, -370, 500, 150], [3300, -540, 540, -390, 540, 170], [3650, -455, 455, -360, 345, 120]];
    const big = [[2400, -480, 480, -400, 400, 115], [2800, -542, 542, -452, 584, 175], [3300, -622, 622, -472, 624, 195], [3740, -520, 520, -440, 382, 155]];
    stack(context, id + "tub", F, outer, "Cockpit tub", "armor");
    stack(context, id + "can", F, outer, "Canopy", "glass");
    stack(context, id + "rim", F, big, "Canopy rim", "gold");
    stack(context, id + "cav", F, inner, "cavity", "frame");
    front(context, id + "win", 0, [[-360, 3610], [360, 3610], [440, 3300], [330, 2860], [140, 2690], [-140, 2690], [-330, 2860], [-440, 3300]], 60, 900, 0, "window", "frame");
    front(context, id + "winb", 0, [[-388, 3650], [388, 3650], [481, 3300], [364, 2835], [156, 2650], [-156, 2650], [-364, 2835], [-481, 3300]], 60, 900, 0, "window big", "frame");
    const solid = function(k)
        {
            return qBodyType(qCreatedBy(id + k, EntityType.BODY), BodyType.SOLID);
        };
    opBoolean(context, id + "b1", { "tools" : solid("cav"), "targets" : qUnion([solid("tub"), solid("can"), solid("rim")]), "operationType" : BooleanOperationType.SUBTRACTION, "keepTools" : true });
    opBoolean(context, id + "b2", { "tools" : solid("win"), "targets" : solid("can"), "operationType" : BooleanOperationType.SUBTRACT_COMPLEMENT, "keepTools" : true });
    opBoolean(context, id + "b3", { "tools" : solid("winb"), "targets" : solid("rim"), "operationType" : BooleanOperationType.SUBTRACT_COMPLEMENT, "keepTools" : true });
    opBoolean(context, id + "b4", { "tools" : solid("win"), "targets" : solid("rim"), "operationType" : BooleanOperationType.SUBTRACTION, "keepTools" : true });
    opBoolean(context, id + "b5", { "tools" : solid("winb"), "targets" : solid("tub"), "operationType" : BooleanOperationType.SUBTRACTION, "keepTools" : true });
    opDeleteBodies(context, id + "bd", { "entities" : qUnion([solid("cav"), solid("win"), solid("winb")]) });
    if (canopyAngle > 0 * degree)
        opTransform(context, id + "open", { "bodies" : qUnion([solid("can"), solid("rim")]),
                    "transform" : rotationAround(line(P(0, 400, 3650), vector(-1, 0, 0)), canopyAngle) });

    stack(context, id + "belly", F, [[2395, -270, 270, 200, 425, 70], [2610, -345, 345, 200, 535, 90]], "Abdomen plate", "plate");
    front(context, id + "bellyg", 0, [[-190, 2570], [0, 2500], [190, 2570], [190, 2540], [0, 2466], [-190, 2540]], 450, 545, 4, "Abdomen chevron", "gold");
    stack(context, id + "collar", F, [[3700, -430, 430, -380, 330, 110], [3850, -300, 300, -280, 220, 90]], "Collar", "armor");
    stack(context, id + "collarg", F, [[3835, -322, 322, -300, 240, 95], [3862, -300, 300, -280, 220, 90]], "Collar trim", "gold");

    for (var m in [1, -1])
    {
        const k = m > 0 ? "L" : "R";
        const S = up(m, 0, 0, 0);
        stack(context, id + ("pec" ~ k), S, [[3110, 500, 640, 150, 560, 50], [3330, 490, 765, -50, 735, 90], [3640, 425, 765, -150, 640, 100], [3745, 450, 680, -150, 420, 70]], "Chest armour", "armor");
        side(context, id + ("pecl" ~ k), S, [[700, 3345], [757, 3345], [752, 3385], [700, 3385]], 570, 700, 0, "Chest lamp", "glow");
        stack(context, id + ("pecp" ~ k), S, [[3440, 520, 735, 560, 722, 40], [3600, 500, 735, 520, 672, 40]], "Chest inlay", "plate");

        // Side escape hatch, laid on the sloped flank of the tub.
        const H = bone(m, [594, 40, 3265], [483, 40, 2565]);
        side(context, id + ("hat" ~ k), H, [[-200, 20], [230, 20], [290, 90], [270, 620], [200, 690], [-180, 690], [-240, 620], [-260, 90]], -6, 22, 8, "Escape hatch", "armor");
        side(context, id + ("hah" ~ k), H, [[-60, 330], [90, 330], [90, 365], [-60, 365]], 20, 50, 6, "Escape hatch release", "safety");

        // Front and side skirt plates (kusazuri).
        for (var i = 0; i < 3; i += 1)
        {
            const z = 2270 - 128 * i;
            const o = 25 * i;
            front(context, id + ("fs" ~ k ~ i), m, [[170, z], [400 + 12 * i, z], [425 + 12 * i, z - 165], [165, z - 165]], 270 + o, 298 + o, 6, "Front skirt plate " ~ (i + 1), "plate");
            front(context, id + ("fsg" ~ k ~ i), m, [[165, z - 150], [424 + 12 * i, z - 150], [425 + 12 * i, z - 165], [165, z - 165]], 296 + o, 306 + o, 0, "Front skirt trim " ~ (i + 1), "gold");
            side(context, id + ("ss" ~ k ~ i), S, [[-190 - 14 * i, z], [140 + 14 * i, z], [165 + 14 * i, z - 165], [-215 - 14 * i, z - 165]], 696 + o, 724 + o, 6, "Side skirt plate " ~ (i + 1), "plate");
            side(context, id + ("ssg" ~ k ~ i), S, [[-213 - 14 * i, z - 150], [163 + 14 * i, z - 150], [165 + 14 * i, z - 165], [-215 - 14 * i, z - 165]], 722 + o, 732 + o, 0, "Side skirt trim " ~ (i + 1), "gold");
        }
    }
}

function buildHead(context is Context, id is Id)
{
    const F = up(0, 0, 0, 0);
    cyl(context, id + "neck", 0, [0, -20, 3840], [0, -10, 3960], 105, "Neck", "frame");
    stack(context, id + "skull", F, [[3930, -125, 125, -150, 150, 40], [4070, -185, 185, -205, 215, 60], [4230, -185, 185, -215, 205, 70], [4350, -105, 105, -150, 100, 50]], "Sensor head", "armor");
    stack(context, id + "mask", F, [[3905, -55, 55, 60, 215, 25], [3990, -110, 110, 60, 258, 45], [4085, -155, 155, 60, 248, 55]], "Face guard", "plate");
    stack(context, id + "visor", F, [[4092, -160, 160, 40, 238, 55], [4168, -168, 168, 40, 234, 55]], "Sensor visor", "glow");
    stack(context, id + "brim", F, [[4170, -208, 208, 20, 292, 80], [4202, -200, 200, 20, 268, 75]], "Helmet brim", "plate");
    side(context, id + "ridge", F, [[230, 4200], [150, 4340], [60, 4400], [-120, 4390], [-235, 4240], [-180, 4210], [100, 4210]], -20, 20, 6, "Helmet ridge", "gold");
    cyl(context, id + "disc", 0, [0, 150, 4275], [0, 285, 4275], 50, "Crest disc", "gold");
    for (var i = 0; i < 3; i += 1)
    {
        const z = 4110 - 70 * i;
        const o = 36 * i;
        stack(context, id + ("nb" ~ i), F, [[z, -205 - o * 0.6, 205 + o * 0.6, -268 - o, -246 - o, 8], [z + 88, -190 - o * 0.6, 190 + o * 0.6, -232 - o, -210 - o, 8]], "Neck guard rear " ~ (i + 1), "plate");
    }
    for (var m in [1, -1])
    {
        const k = m > 0 ? "L" : "R";
        const S = up(m, 0, 0, 0);
        front(context, id + ("horn" ~ k), m, [[25, 4190], [125, 4190], [300, 4320], [405, 4520], [430, 4770], [330, 4590], [205, 4440], [30, 4345]], 236, 264, 8, "Crest horn", "gold");
        for (var i = 0; i < 3; i += 1)
        {
            const z = 4110 - 70 * i;
            const o = 36 * i;
            stack(context, id + ("ns" ~ k ~ i), S, [[z, 220 + o, 242 + o, -240 - o * 0.6, 40, 8], [z + 88, 184 + o, 206 + o, -222 - o * 0.6, 50, 8]], "Neck guard side " ~ (i + 1), "plate");
        }
    }
}

function buildArm(context is Context, id is Id, m)
{
    const S = up(m, 0, 0, 0);
    const sh = [1070, -20, 3420];
    const el = [1100, -90, 2690];
    const wr = [1090, 200, 2010];

    cyl(context, id + "yoke", m, [540, -20, 3480], [960, -20, 3480], 165, "Shoulder yoke", "frame");
    stack(context, id + "paul", S, [[3270, 800, 1290, -300, 300, 80], [3420, 785, 1370, -370, 370, 110], [3700, 800, 1290, -340, 340, 110], [3840, 860, 1120, -220, 220, 80]], "Shoulder armour", "armor");
    stack(context, id + "paulg", S, [[3402, 780, 1380, -378, 378, 112], [3436, 780, 1380, -378, 378, 112]], "Shoulder trim", "gold");
    stack(context, id + "paulp", S, [[3640, 900, 1250, -356, 356, 60], [3690, 900, 1235, -350, 350, 60]], "Shoulder stripe", "plate");
    for (var i = 0; i < 3; i += 1)
    {
        const z = 3180 - 135 * i;
        const o = 28 * i;
        const w = 310 - 12 * i;
        stack(context, id + ("sode" ~ i), S, [[z, 1345 + o, 1375 + o, -w, w, 10], [z + 170, 1312 + o, 1342 + o, -w, w, 10]], "Sode plate " ~ (i + 1), "plate");
        stack(context, id + ("sodeg" ~ i), S, [[z - 12, 1341 + o, 1383 + o, -w - 4, w + 4, 10], [z + 8, 1338 + o, 1380 + o, -w - 4, w + 4, 10]], "Sode trim " ~ (i + 1), "gold");
    }

    const U = bone(m, sh, el);
    side(context, id + "ub", U, [[-85, 0], [85, 0], [85, 735], [-85, 735]], -85, 85, 0, "Upper arm frame", "frame");
    stack(context, id + "ua", U, [[170, -150, 160, -160, 160, 50], [420, -175, 185, -185, 185, 65], [610, -140, 150, -150, 150, 50]], "Upper arm armour", "armor");

    cyl(context, id + "ej", m, [910, -90, 2690], [1290, -90, 2690], 140, "Elbow joint", "frame");
    cyl(context, id + "ec", m, [888, -90, 2690], [1312, -90, 2690], 82, "Elbow pin", "gold");
    side(context, id + "eg", up(m, 1100, -90, 2690), [[-110, 170], [-200, 150], [-335, -10], [-230, -190], [-130, -170], [-160, 0]], -120, 120, 20, "Elbow guard", "plate");

    const L = bone(m, el, wr);
    stack(context, id + "fa", L, [[90, -150, 160, -160, 160, 50], [280, -225, 245, -240, 225, 80], [600, -205, 225, -205, 205, 75], [700, -165, 175, -160, 165, 55]], "Forearm armour", "armor");
    side(context, id + "fp", L, [[-150, 220], [100, 190], [170, 330], [120, 590], [-40, 640], [-160, 500]], 205, 275, 18, "Forearm shield", "plate");
    stack(context, id + "fg", L, [[625, -206, 226, -204, 208, 75], [655, -194, 212, -192, 198, 70]], "Forearm trim", "gold");

    cyl(context, id + "wj", m, [1090, 185, 2050], [1090, 235, 1920], 92, "Wrist joint", "frame");
    const H = up(m, 1090, 235, 0);
    stack(context, id + "palm", H, [[1700, -70, 70, -135, 135, 25], [1935, -80, 80, -110, 110, 30]], "Palm", "frame");
    side(context, id + "back", H, [[-110, 1925], [105, 1925], [140, 1715], [-140, 1715]], 66, 108, 12, "Hand guard", "armor");
    for (var j = 0; j < 4; j += 1)
    {
        const f = 235 - 102 + 68 * j;
        const pts = [[1098, f, 1715], [1088, f, 1570], [1045, f, 1455], [975, f, 1380]];
        for (var i = 0; i < 3; i += 1)
            digit(context, id + ("f" ~ j ~ i), m, pts[i], pts[i + 1], 27 - 2 * i, "Finger " ~ (j + 1) ~ " link " ~ (i + 1));
    }
    const th = [[1060, 345, 1880], [1015, 445, 1770], [975, 455, 1640]];
    for (var i = 0; i < 2; i += 1)
        digit(context, id + ("t" ~ i), m, th[i], th[i + 1], 33 - 3 * i, "Thumb link " ~ (i + 1));
}

function digit(context is Context, id is Id, m, a, b, w, name)
{
    const L = norm(vector(b[0] - a[0], b[1] - a[1], b[2] - a[2]));
    stack(context, id, bone(m, a, b), [[-6, -w, w, -w, w, 8], [L + 2, -w + 3, w - 3, -w + 3, w - 3, 8]], name, "frame");
}

function buildLeg(context is Context, id is Id, m)
{
    const hip = [430, -30, 2090];
    const kn = [520, 150, 1230];
    const an = [600, -50, 330];

    cyl(context, id + "hj", m, [250, -30, 2090], [660, -30, 2090], 175, "Hip joint", "frame");
    cyl(context, id + "hc", m, [650, -30, 2090], [694, -30, 2090], 105, "Hip pin", "gold");

    const T = bone(m, hip, kn);
    side(context, id + "tb", T, [[-95, 0], [95, 0], [95, 880], [-95, 880]], -95, 95, 0, "Thigh frame", "frame");
    stack(context, id + "ta", T, [[110, -170, 180, -180, 170, 60], [280, -205, 225, -215, 225, 80], [640, -175, 195, -175, 200, 70], [735, -140, 150, -130, 150, 50]], "Thigh armour", "armor");
    side(context, id + "tp", T, [[-120, 330], [90, 310], [150, 400], [100, 600], [-50, 650], [-130, 540]], 170, 248, 16, "Thigh side plate", "plate");
    piston(context, id + "tc", m, [500, -290, 1900], [560, -120, 1150], 46, "Knee actuator");

    cyl(context, id + "kj", m, [305, 150, 1230], [735, 150, 1230], 150, "Knee joint", "frame");
    cyl(context, id + "kc", m, [282, 150, 1230], [758, 150, 1230], 90, "Knee pin", "gold");
    side(context, id + "kg", up(m, 520, 150, 1230), [[100, 260], [210, 220], [315, 40], [255, -190], [150, -235], [160, 0]], -165, 165, 28, "Knee guard", "plate");

    const S = bone(m, kn, an);
    stack(context, id + "sa", S, [[110, -160, 170, -170, 180, 60], [330, -215, 235, -275, 230, 85], [700, -235, 255, -235, 215, 80], [860, -255, 275, -225, 245, 70]], "Shin armour", "armor");
    side(context, id + "sr", S, [[150, 200], [262, 320], [262, 690], [250, 800], [180, 800]], -95, 105, 18, "Shin ridge", "plate");
    stack(context, id + "sg", S, [[735, -252, 272, -246, 228, 80], [768, -256, 276, -244, 234, 78]], "Shin trim", "gold");
    for (var i = 0; i < 4; i += 1)
        side(context, id + ("sv" ~ i), S, [[-230, 350 + 62 * i], [-300, 372 + 62 * i], [-300, 396 + 62 * i], [-230, 396 + 62 * i]], -110, 120, 0, "Calf vent " ~ (i + 1), "frame");

    cyl(context, id + "aj", m, [430, -50, 330], [770, -50, 330], 118, "Ankle joint", "frame");
    const G = up(m, 600, -50, 0);
    side(context, id + "sole", G, [[-400, 0], [340, 0], [340, 120], [-380, 130]], -200, 210, 10, "Foot frame", "frame");
    side(context, id + "instep", G, [[-160, 115], [335, 115], [335, 280], [130, 385], [-120, 340]], -200, 210, 35, "Instep armour", "armor");
    side(context, id + "toe1", G, [[300, 0], [665, 0], [695, 55], [640, 150], [480, 238], [300, 268]], -225, -55, 22, "Inner toe", "armor");
    side(context, id + "toe2", G, [[300, 0], [640, 0], [670, 55], [615, 150], [460, 238], [300, 268]], -35, 240, 22, "Outer toe", "armor");
    side(context, id + "heel", G, [[-470, 0], [-170, 0], [-170, 290], [-330, 260], [-495, 110]], -165, 175, 22, "Heel", "plate");
}

function buildBack(context is Context, id is Id, showUav)
{
    const F = up(0, 0, 0, 0);
    stack(context, id + "pack", F, [[2680, -360, 360, -860, -400, 70], [2950, -450, 450, -960, -390, 90], [3500, -430, 430, -940, -390, 90], [3700, -340, 340, -800, -390, 70]], "Power pack", "armor");
    stack(context, id + "packb", F, [[2900, -462, 462, -968, -420, 92], [2945, -464, 464, -972, -420, 92]], "Power pack band", "plate");
    for (var i = 0; i < 7; i += 1)
        side(context, id + ("fin" ~ i), F, [[-900, 3030], [-1010, 3060], [-1000, 3410], [-900, 3440]], -252 + 80 * i, -228 + 80 * i, 0, "Cooling fin " ~ (i + 1), "frame");
    side(context, id + "pyl", F, [[-600, 3660], [-850, 3660], [-1270, 4145], [-1060, 4145]], -75, 75, 14, "Dock pylon", "frame");
    stack(context, id + "deck", F, [[4140, -330, 330, -1510, -850, 100], [4180, -330, 330, -1510, -850, 100]], "UAV dock deck", "plate");
    cyl(context, id + "ring", 0, [0, -1180, 4178], [0, -1180, 4186], 230, "Dock target", "gold");
    for (var m in [1, -1])
    {
        const k = m > 0 ? "L" : "R";
        cyl(context, id + ("acc" ~ k), m, [530, -700, 2830], [530, -700, 3470], 92, "Accumulator", "frame");
        cyl(context, id + ("ac1" ~ k), m, [530, -700, 2790], [530, -700, 2850], 100, "Accumulator lower cap", "gold");
        cyl(context, id + ("ac2" ~ k), m, [530, -700, 3450], [530, -700, 3510], 100, "Accumulator upper cap", "gold");
        cyl(context, id + ("exh" ~ k), m, [270, -700, 3640], [330, -800, 3930], 68, "Exhaust stack", "frame");
    }
    if (showUav)
    {
        stack(context, id + "ub", F, [[4290, -90, 90, -1340, -1020, 30], [4340, -115, 115, -1360, -1000, 40], [4385, -80, 80, -1310, -1050, 30]], "UAV body", "armor");
        ball(context, id + "ueye", [0, -1010, 4300], 38, "UAV camera", "glow");
        var n = 0;
        for (var sx in [1, -1])
        {
            side(context, id + ("sk" ~ (sx + 1)), up(0, sx * 95, 0, 0), [[-1330, 4186], [-1030, 4186], [-1080, 4300], [-1110, 4300], [-1085, 4204], [-1275, 4204], [-1250, 4300], [-1280, 4300]], -8, 8, 0, "UAV skid", "frame");
            for (var sf in [1, -1])
            {
                const c = [212 * sx, -1180 + 212 * sf];
                cyl(context, id + ("arm" ~ n), 0, [0, -1180, 4345], [c[0], c[1], 4345], 14, "UAV arm", "frame");
                cyl(context, id + ("mot" ~ n), 0, [c[0], c[1], 4325], [c[0], c[1], 4392], 26, "UAV motor", "frame");
                cyl(context, id + ("rot" ~ n), 0, [c[0], c[1], 4390], [c[0], c[1], 4396], 160, "UAV rotor disc", "rotor");
                n += 1;
            }
        }
    }
}

function buildCockpit(context is Context, id is Id, showPilot)
{
    const F = up(0, 0, 0, 0);
    stack(context, id + "sb", F, [[2600, -230, 230, -330, 60, 40], [2690, -230, 230, -330, 60, 40]], "Seat base", "frame");
    stack(context, id + "sk", F, [[2680, -225, 225, -335, -255, 25], [3250, -235, 235, -345, -265, 25], [3540, -120, 120, -345, -265, 25]], "Seat back", "frame");
    for (var m in [1, -1])
    {
        const k = m > 0 ? "L" : "R";
        stack(context, id + ("con" ~ k), up(m, 0, 0, 0), [[2720, 260, 400, -60, 340, 25], [2800, 260, 420, -60, 360, 25]], "Side console", "frame");
        cyl(context, id + ("stk" ~ k), m, [300, 250, 2790], [270, 260, 2975], 19, "Control stick", "safety");
    }
    if (showPilot)
    {
        stack(context, id + "pt", F, [[2695, -165, 165, -250, -30, 50], [2950, -150, 150, -245, -40, 55], [3180, -215, 215, -250, -20, 70], [3250, -110, 110, -220, -60, 50]], "Pilot torso", "suit");
        cyl(context, id + "pn", 0, [0, -135, 3230], [0, -125, 3320], 55, "Pilot neck", "suit");
        ball(context, id + "ph", [0, -115, 3400], 122, "Pilot helmet", "helmet");
        stack(context, id + "pv", F, [[3370, -78, 78, -60, 12, 25], [3435, -78, 78, -60, 10, 25]], "Pilot visor", "frame");
        for (var m in [1, -1])
        {
            const k = m > 0 ? "L" : "R";
            cyl(context, id + ("pu" ~ k), m, [222, -135, 3165], [290, 20, 2930], 54, "Pilot upper arm", "suit");
            ball(context, id + ("pe" ~ k), [290 * m, 20, 2930], 52, tagOf(m) ~ "Pilot elbow", "suit");
            cyl(context, id + ("pf" ~ k), m, [290, 20, 2930], [272, 250, 2945], 43, "Pilot forearm", "suit");
            cyl(context, id + ("pt" ~ k), m, [95, -130, 2775], [140, 250, 2890], 76, "Pilot thigh", "suit");
            ball(context, id + ("pk" ~ k), [140 * m, 250, 2890], 74, tagOf(m) ~ "Pilot knee", "suit");
            cyl(context, id + ("ps" ~ k), m, [140, 250, 2890], [140, 270, 2560], 56, "Pilot shin", "suit");
        }
    }
}

function buildPerson(context is Context, id is Id)
{
    // 1.75 m figure for scale.
    const x = -2250;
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

annotation { "Feature Type Name" : "Susanoo CL-06" }
export const susanooCL06 = defineFeature(function(context is Context, id is Id, definition is map)
    precondition
    {
        annotation { "Name" : "Canopy opening" }
        isAngle(definition.canopyAngle, CANOPY_BOUNDS);

        annotation { "Name" : "Show pilot", "Default" : true }
        definition.showPilot is boolean;

        annotation { "Name" : "Show docked UAV", "Default" : true }
        definition.showUav is boolean;

        annotation { "Name" : "Show 1.75 m scale figure", "Default" : true }
        definition.showPerson is boolean;
    }
    {
        buildTorso(context, id + "torso", definition.canopyAngle);
        buildHead(context, id + "head");
        buildArm(context, id + "armL", 1);
        buildArm(context, id + "armR", -1);
        buildLeg(context, id + "legL", 1);
        buildLeg(context, id + "legR", -1);
        buildBack(context, id + "back", definition.showUav);
        buildCockpit(context, id + "cockpit", definition.showPilot);

        // Placeholder mass roll-up, printed to the FeatureScript console.
        var mass = 0;
        var moment = vector(0, 0, 0);
        for (var b in evaluateQuery(context, qBodyType(qCreatedBy(id, EntityType.BODY), BodyType.SOLID)))
        {
            const rho = ROLES[getAttribute(context, { "entity" : b, "name" : "susRole" })].rho;
            const kg = evVolume(context, { "entities" : b }) / (meter ^ 3) * rho;
            mass += kg;
            moment += evApproximateCentroid(context, { "entities" : b }) / meter * kg;
        }
        const cg = moment / mass;
        const bounds = evBox3d(context, { "topology" : qBodyType(qCreatedBy(id, EntityType.BODY), BodyType.SOLID), "tight" : true });
        println("CL-06 parts " ~ size(evaluateQuery(context, qBodyType(qCreatedBy(id, EntityType.BODY), BodyType.SOLID)))
                ~ " | placeholder mass kg " ~ round(mass) ~ " | CG forward m " ~ (-cg[1]) ~ " lateral " ~ cg[0] ~ " height " ~ cg[2]
                ~ " | envelope m " ~ toString((bounds.maxCorner - bounds.minCorner) / meter));

        if (definition.showPerson)
            buildPerson(context, id + "person");
    }, { "canopyAngle" : 0 * degree, "showPilot" : true, "showUav" : true, "showPerson" : true });
