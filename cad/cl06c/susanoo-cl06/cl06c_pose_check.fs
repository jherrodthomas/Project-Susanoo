FeatureScript 3149;
import(path : "onshape/std/common.fs", version : "3149.0");

// Project Susanoo - 3D clash check of CL-06C in a pose: moving parts against the rest, and a 1.88 m mannequin
// (no arms) at each boarding or escape posture found by cl06c-sim/boarding.py. Concept geometry, not a design.

const STAGE_BOUNDS = { (unitless) : [0, 0, 8] } as IntegerBoundSpec;

// Points [axis, z] in mm: ankle, knee, hip, shoulder, head centre. Entry: axis = forward, suit kneeling, canopy 95 deg.
const ENTRY = [
        ["ground", [[1695, 73], [1766, 530], [1836, 986], [1854, 1549], [1861, 1765]]],
        ["tread 1", [[1293, 443], [1262, 904], [1230, 1364], [1285, 1925], [1307, 2140]]],
        ["tread 2", [[1152, 813], [1266, 1261], [1379, 1707], [1401, 2271], [1409, 2487]]],
        ["tread 3", [[1010, 1183], [784, 1586], [944, 2018], [987, 2580], [1003, 2796]]],
        ["stepping in", [[345, 1186], [295, 1646], [672, 1911], [769, 2467], [806, 2680]]],
        ["turning", [[345, 1186], [436, 1640], [-22, 1686], [-26, 2250], [-27, 2466]]],
        ["seated", [[385, 1206], [435, 1666], [-17, 1574], [-18, 2138], [-18, 2354]]]];
const ESCAPE = [["squat on step, hatch 120 deg", [[950, 3203], [1329, 3468], [885, 3591], [1238, 4031], [1406, 4167]]]]; // axis = outward, suit standing

function solids(id is Id)
{
    return qBodyType(qCreatedBy(id, EntityType.BODY), BodyType.SOLID);
}

function nameOf(context is Context, body is Query)
{
    const n = getAttribute(context, { "entity" : body, "name" : "susLabel" });
    return n == undefined ? "mannequin" : n;
}

function matching(context is Context, bodies is array, pattern)
{
    var out = [];
    for (var b in bodies)
        if (match(nameOf(context, b), ".*(" ~ pattern ~ ").*").hasMatch)
            out = append(out, b);
    return out;
}

function without(context is Context, bodies is array, pattern)
{
    var out = [];
    for (var b in bodies)
        if (!match(nameOf(context, b), ".*(" ~ pattern ~ ").*").hasMatch)
            out = append(out, b);
    return out;
}

function clashes(context is Context, a is array, b is array)
{
    if (size(a) == 0 || size(b) == 0)
        return "not present";
    var found = {};
    for (var c in evCollision(context, { "tools" : qUnion(a), "targets" : qUnion(b) }))
    {
        if (c['type'] != ClashType.NONE && c['type'] != ClashType.ABUT_NO_CLASS && c['type'] != ClashType.ABUT_TOOL_OUT_TARGET)
            found[nameOf(context, c.toolBody) ~ " / " ~ nameOf(context, c.targetBody)] = true;
    }
    return size(found) ~ (size(found) == 0 ? "" : " " ~ toString(keys(found)));
}

function person(context is Context, id is Id, pts is array, escape is boolean)
{
    const at = function(p, side)
        {
            return (escape ? vector(-p[0], 90 + side, p[1]) : vector(side, -p[0], p[1])) * millimeter;
        };
    const r = [58, 80, 115];
    for (var i = 0; i < 3; i += 1)
        for (var s in [-110, 110])
            fCylinder(context, id + ("c" ~ i ~ (s > 0 ? "a" : "b")), { "bottomCenter" : at(pts[i], s), "topCenter" : at(pts[i + 1], s), "radius" : r[i] * millimeter });
    opSphere(context, id + "head", { "center" : at(pts[4], 0), "radius" : 135 * millimeter });
    const q = solids(id);
    setProperty(context, { "entities" : q, "propertyType" : PropertyType.NAME, "value" : "Mannequin (1.88 m)" });
    setProperty(context, { "entities" : q, "propertyType" : PropertyType.APPEARANCE, "value" : color(0.95, 0.42, 0.08) });
}

annotation { "Feature Type Name" : "CL-06C pose check" }
export const poseCheck = defineFeature(function(context is Context, id is Id, definition is map)
    precondition
    {
        annotation { "Name" : "Escape (suit standing)" }
        definition.escape is boolean;

        annotation { "Name" : "Check the mannequin", "Default" : true }
        definition.person is boolean;

        annotation { "Name" : "Keep posture number (0 = none)" }
        isInteger(definition.stage, STAGE_BOUNDS);
    }
    {
        const all = without(context, evaluateQuery(context, qAllModifiableSolidBodies()), "Pilot|Scale figure");
        const canopy = matching(context, all, "Canopy");
        const hatch = matching(context, all, "Escape hatch");
        const legs = matching(context, all, "Hip|Thigh|Knee|knee|Shank|Ankle|Foot|toe|Heel");
        const arms = matching(context, all, "houlder|Elbow|Upper arm|Forearm|Wrist|claw|Claw");
        const access = matching(context, all, "Entry ladder|Escape ladder");
        println("canopy vs rest: " ~ clashes(context, canopy, without(context, all, "Canopy")));
        println("hatches vs rest: " ~ clashes(context, hatch, without(context, all, "Escape hatch")));
        println("arms vs legs: " ~ clashes(context, arms, legs));
        println("legs vs body: " ~ clashes(context, matching(context, legs, "Thigh|Knee|knee|Shank|Ankle|Foot|toe|Heel"), without(context, all, "Hip|Thigh|Knee|knee|Shank|Ankle|Foot|toe|Heel|houlder|Elbow|Upper arm|Forearm|Wrist|claw|Claw")));
        println("ladders vs arms, legs, hatches, canopy: " ~ clashes(context, access, concatenateArrays([arms, legs, hatch, canopy])));
        // Power pack (bodies tagged by the suit feature).
        var pack = [];
        var rest = [];
        for (var b in all)
        {
            if (getAttribute(context, { "entity" : b, "name" : "susPack" }) == true)
                pack = append(pack, b);
            else
                rest = append(rest, b);
        }
        println("power pack vs rest of suit and drone: " ~ clashes(context, pack, rest));
        var inner = {};
        for (var i = 0; i < size(pack) - 1; i += 1)
        {
            const c = clashes(context, [pack[i]], subArray(pack, i + 1));
            if (c != "0")
                inner[c] = true;
        }
        println("power pack parts vs each other: " ~ size(inner) ~ " " ~ toString(keys(inner)));
        const gap = function(a, b)
            {
                return round(evDistance(context, { "side0" : qUnion(a), "side1" : qUnion(b) }).distance / millimeter);
            };
        const housing = matching(context, pack, "Power pack housing");
        println("gaps mm: housing to legs " ~ gap(housing, without(context, legs, "Hip")) ~ " | pack to arms " ~ gap(without(context, pack, "Arm power cable"), arms)
                ~ " | pack to hatches " ~ gap(pack, hatch) ~ " | exhaust outlet to hatches " ~ gap(matching(context, pack, "Exhaust outlet"), hatch)
                ~ " | pack to ladders " ~ gap(pack, access) ~ " | exhaust to generator " ~ gap(matching(context, pack, "Exhaust pipe"), matching(context, pack, "Generator"))
                ~ " | exhaust to arm cable " ~ gap(matching(context, pack, "Exhaust|ilencer"), matching(context, pack, "Arm power cable")));
        if (definition.person)
        {
            const poses = definition.escape ? ESCAPE : ENTRY;
            for (var i = 0; i < size(poses); i += 1)
            {
                const k = id + ("p" ~ i);
                person(context, k, poses[i][1], definition.escape);
                println(poses[i][0] ~ ": " ~ clashes(context, evaluateQuery(context, solids(k)), all));
                if (definition.stage != i + 1)
                    opDeleteBodies(context, id + ("d" ~ i), { "entities" : solids(k) });
            }
        }
    }, { "escape" : false, "person" : true, "stage" : 0 });
