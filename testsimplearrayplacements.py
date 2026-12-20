def is_geo_parent(obj):
    if obj.hasExtension("App::GeoFeatureGroupExtension"):
        return True
    if obj.hasExtension("App::OriginGroupExtension"):
        return True
    if obj.TypeId == "App::LinkGroup":
        return True
    if obj.TypeId == "App::Link" \
            and obj.LinkedObject is not None \
            and obj.LinkedObject.TypeId == "App::DocumentObjectGroup":
        return True
    return False


def get_geo_parent(obj):
    for itm in obj.InList:
        if is_geo_parent(itm) \
                and (obj in getattr(itm, "Group", []) or obj in getattr(itm, "ElementList", [])):
            return itm
    return None


def get_global_placement(obj):
    if obj.TypeId == "App::Link" and obj.LinkedObject and obj.LinkTransform:
        place = obj.Placement * obj.LinkedObject.Placement
    elif obj.TypeId == "App::LinkElement":
        place = obj.Document.getObject(obj._LinkOwner).Placement * obj.Placement
    else:
        place = obj.Placement
    parent = get_geo_parent(obj)
    while parent is not None:
        place = parent.Placement * place
        parent = get_geo_parent(parent)
    return place


def get_global_placements(obj):
    if not hasattr(obj, "Placement"):
        return []
    obj_inlst = obj.InListRecursive
    doc_roots = obj.Document.RootObjectsIgnoreLinks
    places = []
    done_paths = []
    for root in obj_inlst:
        if root not in doc_roots:
            continue
        paths = root.getPathsByOutList(obj)
        if not paths:
            continue
        for path in paths:
            clean_path = []
            link_found = False
            for itm in path:
                if not hasattr(itm, "Placement"):
                    continue
                elif link_found:
                    if itm.TypeId != "App::Link":
                        link_found = False
                    if obj.TypeId == "App::LinkElement":
                        clean_path.append(obj)
                    continue
                elif itm == obj:
                    if obj.TypeId == "App::Link" and obj.LinkedObject and obj.LinkTransform:
                        clean_path.extend([obj, obj.LinkedObject])
                    elif obj.TypeId == "App::LinkElement":
                        clean_path.extend([obj.Document.getObject(obj._LinkOwner), obj])
                    else:
                        clean_path.append(obj)
                elif is_geo_parent(itm):
                    clean_path.append(itm)
                elif itm.TypeId == "App::Link":
                    if itm.LinkedObject != obj:
                        clean_path.append(itm)
                        link_found = True
            if not clean_path:
                continue
            if clean_path in done_paths:
                continue
            done_paths.append(clean_path)
            if len(clean_path) == 1:
                places.append(clean_path[0].Placement)
            else:
                subname = ".".join([o.Name for o in clean_path[1:]] + [""])
                places.append(
                    App.GeoFeature.getGlobalPlacementOf(clean_path[-1], clean_path[0], subname)
                )
    if places:
        return places
    return [obj.Placement]


Gui.Selection.clearSelection()
Gui.Selection.addSelection('simplearrayplacements','Box')
Gui.Selection.addSelection('simplearrayplacements','Part','Link001.')
Gui.Selection.addSelection('simplearrayplacements','Link','Array.Array_i0.')
Gui.Selection.addSelection('simplearrayplacements','Array','Array_i0.')


dict = {}
for sel in Gui.Selection.getSelectionEx('',0):
    for path in sel.SubElementNames if sel.SubElementNames else ['']:
        placement = sel.Object.getSubObject(path, retType=3)
        obj, matrix, pyobj = sel.Object.getSubObject(path, retType=2)
        fullpath = f'{sel.Object.Name +'.'+ path}'
        dict[fullpath] = placement
        placement_script_one = get_global_placement(obj) 
        placements_script = get_global_placements(obj)
#        print(f'placements: {placements_script}\n')
        matched_placements_script = [pl for pl in placements_script if placement.isSame(pl, 1e-6)]
        if len(matched_placements_script) == 1:
            matched_placement_script = matched_placements_script[0]
            pof = App.GeoFeature.getGlobalPlacementOf(obj, sel.Object, path)
            print(f'{sel.Object.Name +'.'+ path}:\n {placement.isSame(matched_placement_script, 1e-12)}\n {placement.isSame(placement_script_one, 1e-12)}\nFrom get_global_placement {placement_script_one}\nFrom Script {matched_placement_script}\nFrom retType=3 {placement}\nFrom getGlobalPlacementOf {pof}\n\n')
        else:
            print(f'{sel.Object.Name +'.'+ path}:\nError\n\n')

for sel in Gui.Selection.getSelectionEx('',0):
    for path in sel.SubElementNames if sel.SubElementNames else ['']:
        placement = sel.Object.getSubObject(path, retType=3)
        obj, matrix, pyobj = sel.Object.getSubObject(path, retType=2)
        fullpath = f'{sel.Object.Name +'.'+ path}'
        print(f'get_global_placements({fullpath})')
        placements_script = get_global_placements(obj)
        placement_script_one = get_global_placement(obj)
        for pl in placements_script:
            for key in dict:
                if dict[key].isSame(pl, 1e-12):
                    print(f' contains {key}')
        for key in dict:
            if dict[key].isSame(placement_script_one, 1e-12):
                print(f'getglobal_placement(obj) returns {key}\n')
    


