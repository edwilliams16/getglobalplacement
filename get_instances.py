"""Find every instance of a FreeCAD object in its document."""

import FreeCAD


def get_instances(obj):
    """Return a list of (root, path) tuples, one per instance of obj.

    root is a DocumentObject and path is a subname string ('' when the root
    is itself the instance), so each tuple can be used directly:
        root.getSubObject(path, retType=4)  # matrix
        root.getSubObject(path, retType=3)  # global placement
        root.getSubObject(path, retType=2)  # obj, matrix, pyobj
        root.getSubObject(path, retType=1)  # obj
        root.getSubObject(path, retType=0)  # pyobj
        Gui.Selection.addSelection(doc.Name, root.Name, path)

    An instance is obj itself, or any link / array element / Draft clone that
    resolves to obj, wherever it appears in the document of obj. The inputs of a
    feature (see _INPUT_PROPERTIES and _PROXY_INPUT_PROPERTIES) are reported inside it:
    ('Cut', 'Box.') rather than ('Box', '').
    """
    found = []
    
    def walk(root, path, current, siblings=()):
        if _resolves_to(current, obj):
            found.append((root, path))
        children = _children(current)
        if current.isDerivedFrom("App::DocumentObjectGroup"):
            # A Part lists the members of its plain groups as its own children
            # too, so skip the ones already reached that way.
            children = [c for c in children if c[1] not in siblings]
        members = [child for _, child in children]
        for name, child in children:
            if not _is_input(child, members):
                walk(root, path + name, child, members)
    
    roots = [o for o in obj.Document.Objects if _is_root(o)]
    for root in roots:
        if _is_input(root, roots):
            continue
        if root.isDerivedFrom("App::DocumentObjectGroup"):
            # A plain group has no placement: its members are roots themselves.
            if root == obj:
                found.append((root, ""))
            continue
        walk(root, "", root)
    return found


def get_instance_placement(root, path, in_result=False):
    """Return the global placement of an instance found by get_instances().

    This only matters for the input of a feature (see _feature_inputs), such
    as ('Cut', 'Box.'). For anything else both settings give the same result.

    in_result=False: where the GUI shows the input itself. The placement of
        the feature does not move it.
    in_result=True: where the input ends up in the finished feature, so the
        placement of the feature is applied. The scaling or mirroring itself
        is not included: a placement cannot hold it.

    root.getSubObject(path, retType=3) mixes the two: it applies the placement
    of a feature that is the root, but not of one inside a Part.

    Curves' Discretize and Helical sweep build a misplaced or distorted shape
    inside a Part that has been moved, because they mix global and local
    positions. in_result=True gives the place the shape should have there.

    Features that fit or wrap an input onto something else (Curves' Profile
    support plane, Map on face and Sketch on surface) leave no such place, so
    for their inputs only in_result=False is meaningful.

    A link to a feature shows only the finished feature, never its inputs, so
    below such a link in_result=True is always used.
    A trailing face, edge or vertex is ignored.
    """
    result = FreeCAD.Placement()
    start, sub = root, ""
    for name in path.split(".")[:-1]:
        parent = start.getSubObject(sub, retType=1)
        child = start.getSubObject(sub + name + ".", retType=1)
        if parent is None or child is None:
            raise ValueError("%s has no subobject '%s'" % (_name(root), path))
        target = parent.getLinkedObject(True) or parent
        if child not in _feature_inputs(target):
            sub += name + "."
            continue
        result = result * start.getSubObject(sub, retType=3)
        if parent != target or sub[:-1].rpartition(".")[2].isdigit():
            # Reached through a link, or an element ('0.') of a collapsed array.
            in_result = True
        if not in_result:
            # The input sits next to the feature, in the same container.
            result = result * parent.Placement.inverse()
        # A link replaces the placement of its target, unless its
        # LinkTransform is on: then both apply.
        while getattr(parent, "LinkTransform", False):
            linked = parent.getLinkedObject(False)
            if linked is None or linked == parent:
                break
            parent = linked
            result = result * parent.Placement
        if in_result and _takes_over_placement(target):
            result = result * child.Placement.inverse()
        start, sub = child, ""
    return result * start.getSubObject(sub, retType=3)


def _is_root(obj):
    """True if obj sits directly in global space, not inside a container."""
    if obj.getParentGeoFeatureGroup() is not None:
        return False
    # Link elements and members of link groups belong to their parent.
    return not any(obj in (getattr(parent, "ElementList", None) or [])
                   for parent in obj.InList)


# Properties holding the inputs of each type of Part feature.
_INPUT_PROPERTIES = {
    "Part::Boolean": ("Base", "Tool"),  # Cut, Fuse, Common, Section
    "Part::MultiFuse": ("Shapes",),
    "Part::MultiCommon": ("Shapes",),
    "Part::Compound": ("Links",),
    "Part::Scale": ("Base",),
    "Part::Extrusion": ("Base",),
    "Part::Mirroring": ("Source",),
    "Part::Fillet": ("Base",),
    "Part::Chamfer": ("Base",),
    "Part::Revolution": ("Source",),
    "Part::Loft": ("Sections",),
    "Part::Sweep": ("Sections", "Spine"),
    "Part::Offset": ("Source",),  # also Offset2D
    "Part::Thickness": ("Faces",),
    "Part::RuledSurface": ("Curve1", "Curve2"),
}


# The same for features made by Python workbenches, by "module.class" of their
# Proxy. These are the objects the workbench shows under the feature in the tree.
_PROXY_INPUT_PROPERTIES = {
    # Curves
    "JoinCurves.join": ("Base",),
    "segmentSurfaceFP.SegmentSurface": ("Source",),
    "curveOnSurfaceFP.cosFP": ("InputEdge",),
    "TrimFace.trimFace": ("Face", "Tool", "DirVector"),
    "mixed_curve.MixedCurveFP": ("Shape1", "Shape2"),
    "Discretize.Discretization": ("Edge",),
    "gordonFP.gordonFP": ("Sources",),
    "ProfileSupportFP.ProfileSupportFP": ("ProfileShape",),
    "pipeshellFP.pipeShell": ("Profiles", "Spine"),
    "Truncate_Extend_FP.TruncateExtendFP": ("Source", "Cutter"),
    "HelicalSweepFP.HelicalSweepFP": ("Profile",),
    "splitCurves_2.split": ("Source",),
    "curveExtendFP.extend": ("Edge",),
    "approximate.Approximate": ("PointObject",),
    "multiLoftFP.MultiLoftFP": ("Sources",),
    "MapOnFaceFP.MapOnFaceFP": ("Sources", "TargetFlatMap"),
    "blendSolidFP.BlendSolidProxy": ("Sources",),
    "RectangularFaceFP.RectangularFaceFP": ("Face",),
    "joinSurfacesFP.JoinSurfaceFP": ("Faces",),
    "Sketch_On_Surface.sketchOnSurface": ("Sketch",),
    # lattice2, as if its "weak parenting" preference were off
    "lattice2Resample.LatticeResample": ("Base",),
    "lattice2Invert.LatticeInvert": ("Base",),
    "lattice2ArrayFilter.LatticeArrayFilter": ("Base", "Stencil"),
    "lattice2JoinArrays.JoinArrays": ("Links",),
    "lattice2ProjectArray.LatticeProjectArray": ("Base",),
    "lattice2ScLERP.LatticeScLERP": ("Placement1Ref", "Placement2Ref"),
    "lattice2PopulateCopies.LatticePopulateCopies":
        ("Object", "PlacementsTo", "PlacementsFrom"),
    "lattice2PopulateChildren.LatticePopulateChildren":
        ("Object", "PlacementsTo", "PlacementsFrom"),
    "lattice2Downgrade._latticeDowngrade": ("Base",),
    "FuseCompound2._FuseCompound": ("Base",),
    "CompoundFilter2._CompoundFilter": ("Base", "Stencil"),
    "lattice2MultiCut.MultiCut": ("Base", "Tool"),
    "lattice2MultiFuse.MultiFuse": ("Base", "Tool"),
    "lattice2Slice.LatticeSlice": ("Base", "Tool"),
    "lattice2Mirror.LatticeMirror": ("Object", "Pivot"),
    "lattice2ParaSeries.LatticeParaSeries": ("Object",),
    "lattice2TopoSeries.LatticeTopoSeries": ("ObjectToTake",),
}


def _proxy_key(obj):
    """Return the "module.class" of the Proxy of a Python feature, or None."""
    proxy = getattr(obj, "Proxy", None)
    if proxy is None:
        return None
    return "%s.%s" % (type(proxy).__module__.rpartition(".")[2], type(proxy).__name__)


def _feature_inputs(obj):
    """Return the objects a feature is made from, [] for other objects."""
    properties = []
    for type_id, names in _INPUT_PROPERTIES.items():
        if obj.isDerivedFrom(type_id):
            properties += names
    key = _proxy_key(obj)
    if key in _PROXY_INPUT_PROPERTIES and _claims_inputs(obj, key):
        properties += _PROXY_INPUT_PROPERTIES[key]

    inputs = []
    for name in properties:
        value = getattr(obj, name, None)
        for item in value if isinstance(value, list) else [value]:
            if isinstance(item, tuple):
                item = item[0]  # (object, [edges or faces]), as in Sweep.Spine
            if item is not None and item not in inputs:
                inputs.append(item)
    return inputs


def _claims_inputs(obj, key):
    """False for the few Curves features set up to leave their inputs alone."""
    if key == "JoinCurves.join":
        return getattr(obj, "ClaimChildren", True)
    if key in ("RectangularFaceFP.RectangularFaceFP", "joinSurfacesFP.JoinSurfaceFP"):
        return getattr(obj.ViewObject, "ClaimChildren", True)
    if key == "blendSolidFP.BlendSolidProxy":
        return obj.ShapeType == "Fused"  # otherwise only the blend is made
    if key == "segmentSurfaceFP.SegmentSurface":
        # One face picked from a larger object does not use up that object.
        return bool(obj.Source) and len(obj.Source[0].Shape.Faces) == 1
    return True


def _is_input(obj, others):
    """True if obj is an input of a feature that is one of others."""
    return any(parent in others and obj in _feature_inputs(parent)
               for parent in obj.InList)


def _resolves_to(current, obj):
    """True if current is obj, or a chain of links and clones leading to obj."""
    seen = set()
    pending = [current]
    while pending:
        current = pending.pop()
        if current is None or current in seen:
            continue
        if current == obj:
            return True
        seen.add(current)
        pending.append(current.getLinkedObject(False))
        if getattr(getattr(current, "Proxy", None), "Type", None) == "Clone":
            pending += current.Objects  # a Draft clone is not a link
    return False


def _takes_over_placement(obj):
    """True if the input's placement is already part of the feature's own.

    Only Curves' Split curve does this, unless it cuts up a whole wire.
    """
    if _proxy_key(obj) != "splitCurves_2.split":
        return False
    whole_wire = not any(obj.Source[1])
    cuts = (getattr(obj, "Values", None) or getattr(obj, "CuttingObjects", None)
            or getattr(obj, "Number", 0) > 1 or getattr(obj, "Distance", 0))
    return not (whole_wire and cuts) or getattr(obj, "KeepSolid", False)


def _name(obj):
    """Return the internal name of obj.

    Not obj.Name: some Curves features add a property called Name that hides it.
    """
    return obj.FullName.rpartition("#")[2]


def _children(parent):
    """Return (subname, object) for each direct child of parent."""
    names = list(parent.getSubObjects())
    # getSubObjects() leaves out the features of a Body, group members that
    # another feature claims in the tree (GUI only, e.g. the base of a Scale),
    # and origins with their axes, planes and point.
    target = parent.getLinkedObject(True) or parent
    if target.hasExtension("App::GroupExtension"):
        names += [_name(f) + "." for f in target.Group]
    names += [_name(o) + "." for o in _feature_inputs(target)]
    origin = getattr(target, "Origin", None)
    if hasattr(origin, "OriginFeatures"):
        names.append(_name(origin) + ".")
    names += [_name(f) + "." for f in getattr(target, "OriginFeatures", [])]
    children = []
    for name in dict.fromkeys(names):
        if not name.endswith("."):
            continue  # a face, edge or vertex, not an object
        child = parent.getSubObject(name, retType=1)
        if child is None:
            continue
        # Expanded arrays report elements by index ('0.'); use the element's
        # name ('Array_i0.') instead, as the selection does.
        # Collapsed arrays have no element objects, so there the index stays.
        if name[:-1].isdigit() and child.isDerivedFrom("App::LinkElement"):
            name = _name(child) + "."
        children.append((name, child))
    return children
