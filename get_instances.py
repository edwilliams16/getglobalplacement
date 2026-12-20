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
    Part feature (see _INPUT_PROPERTIES) are reported inside it:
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
            raise ValueError("%s has no subobject '%s'" % (root.Name, path))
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


def _feature_inputs(obj):
    """Return the objects a Part feature is made from, [] for other objects."""
    inputs = []
    for type_id, properties in _INPUT_PROPERTIES.items():
        if not obj.isDerivedFrom(type_id):
            continue
        for name in properties:
            value = getattr(obj, name)
            if isinstance(value, tuple):
                value = value[0]  # (object, [edges or faces]), as in Sweep.Spine
            inputs += value if isinstance(value, list) else [value]
    return [o for o in inputs if o is not None]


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


def _children(parent):
    """Return (subname, object) for each direct child of parent."""
    names = list(parent.getSubObjects())
    # getSubObjects() leaves out the features of a Body, group members that
    # another feature claims in the tree (GUI only, e.g. the base of a Scale),
    # and origins with their axes, planes and point.
    target = parent.getLinkedObject(True) or parent
    if target.hasExtension("App::GroupExtension"):
        names += [f.Name + "." for f in target.Group]
    names += [o.Name + "." for o in _feature_inputs(target)]
    origin = getattr(target, "Origin", None)
    if hasattr(origin, "OriginFeatures"):
        names.append(origin.Name + ".")
    names += [f.Name + "." for f in getattr(target, "OriginFeatures", [])]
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
            name = child.Name + "."
        children.append((name, child))
    return children
