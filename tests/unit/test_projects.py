"""One folder per model: where the model, its exports, print kit and pictures go."""

import os

from claudebridge.bridge import projects

J = os.path.join                     # expected paths are built like the code builds them (\ on Windows)
HOME = J(os.sep, "Users", "k")
ROOT = J(HOME, "Documents", "FreeCAD Projects")


def test_a_folder_name_is_safe_on_every_system():
    assert projects.folder_name("Duplo Dollhouse") == "Duplo Dollhouse"
    assert projects.folder_name('Roof: v2/"final"?') == "Roof_ v2_final_"
    assert projects.folder_name("  ") == "Model"


def test_an_unsaved_model_gets_its_own_folder_under_the_root():
    assert projects.project_folder("", "Dollhouse", ROOT, HOME) == J(ROOT, "Dollhouse")
    assert projects.model_path(J(ROOT, "Dollhouse"), "Dollhouse") == J(ROOT, "Dollhouse", "Dollhouse.FCStd")


def test_a_model_in_its_own_folder_keeps_it_and_a_loose_one_gets_a_project_folder():
    own = projects.project_folder(J(HOME, "Documents", "RS5", "RS5.FCStd"), "RS5 demo", ROOT, HOME)
    assert own == J(HOME, "Documents", "RS5")
    for loose in (J(HOME, "Labrador.FCStd"), J(HOME, "Documents", "Labrador.FCStd"),
                  J(HOME, "Desktop", "Labrador.FCStd"), J(ROOT, "Labrador.FCStd")):
        assert projects.project_folder(loose, "Labrador", ROOT, HOME) == J(ROOT, "Labrador"), loose


def test_a_bare_file_name_lands_in_the_project_folder():
    folder = J(ROOT, "Dollhouse")
    assert projects.place("house.3mf", "export", folder) == J(folder, "exports", "house.3mf")
    assert projects.place("Dollhouse", "save", folder) == J(folder, "Dollhouse.FCStd")
    given = J(os.sep, "tmp", "x.stl")
    assert projects.place(given, "export", folder) == os.path.abspath(given), "a path the user gave stays"
    assert projects.place("~/x.stl", "export", folder) == os.path.abspath(os.path.expanduser("~/x.stl"))
    assert projects.place(J("exports", "x.stl"), "export", folder) == J(folder, "exports", "x.stl"), \
        "a relative path counts from the project folder, not from FreeCAD's working directory"
    assert projects.place(J("renders", "front.png"), "export", folder) == J(folder, "renders", "front.png")


def test_the_context_tells_claude_where_files_go():
    text = projects.context("", "Dollhouse", ROOT, HOME)
    assert J(ROOT, "Dollhouse", "Dollhouse.FCStd") in text and "exports/" in text
    text = projects.context("", "Unnamed1", ROOT, HOME)
    assert "Unnamed" not in text and "name" in text and ROOT in text, "two new models must not share a file"
    text = projects.context(J(HOME, "Labrador.FCStd"), "Labrador", ROOT, HOME)
    assert J(ROOT, "Labrador") in text and "loose" in text


def _made(folder, *names, age=0.0):
    """Files that were written `age` seconds ago."""
    out = []
    for name in names:
        path = folder.joinpath(*name.split("/"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x", encoding="utf-8")
        os.utime(path, (NOW - age, NOW - age))
        out.append(str(path))
    return out


NOW = 1_800_000_000.0


def _latest(folder, model, root=None):
    return projects.latest_exports(str(folder), str(folder / model), "Box", str(root or folder.parent))


def test_the_current_print_files_are_the_newest_ones_made_together(tmp_path):
    box = tmp_path / "Box"
    _made(box, "Box.FCStd", age=500)
    _made(box, "exports/old.3mf", "exports/Box.step", age=9000)
    _made(box, "exports/photo.png", "exports/Box.gcode", age=1)
    lid, plate = _made(box, "exports/Lid.3mf", age=110) + _made(box, "exports/Plate.3mf", age=100)
    _made(box, "exports/Lid.stl", age=90)
    assert _latest(box, "Box.FCStd") == [lid, plate], "one export, sorted by name; the 3MF stands for its STL"


def test_a_print_folder_counts_as_one_kit_however_long_it_took(tmp_path):
    box = tmp_path / "Box"
    _made(box, "Box.FCStd", age=9000)
    _made(box, "print/Old/1.3mf", age=8000)
    two, one = _made(box, "print/Plates/2.3mf", age=7000), _made(box, "print/Plates/1.3mf", age=50)
    assert _latest(box, "Box.FCStd") == one + two


def test_without_3mf_the_newest_export_of_another_kind_counts(tmp_path):
    box = tmp_path / "Box"
    _made(box, "Box.FCStd")
    assert _latest(box, "Box.FCStd") == []
    assert _latest(tmp_path / "nowhere", "Box.FCStd") == []
    step = _made(box, "exports/Box.step", age=50)
    _made(box, "exports/old.3mf", age=9000)
    assert _latest(box, "Box.FCStd") == step


def test_exports_of_a_neighbour_model_are_not_taken_for_this_ones(tmp_path):
    shared = tmp_path / "cad"
    _made(shared, "Box.FCStd", "Car.FCStd")
    own = _made(shared, "Box_v2.3mf", age=500)
    _made(shared, "Car.3mf", age=5)
    assert _latest(shared, "Box.FCStd", root=tmp_path / "Projects") == own
    assert _latest(shared, "Box.FCStd", root=tmp_path) != own, "a project folder belongs to one model"


def test_exports_count_as_older_only_when_the_model_was_saved_well_after(tmp_path):
    model = _made(tmp_path, "Box.FCStd", age=100)[0]
    assert projects.older([_made(tmp_path, "a.3mf", age=900)[0]], model)
    assert not projects.older([_made(tmp_path, "b.3mf", age=130)[0]], model), "the save right after the export"
    assert not projects.older([_made(tmp_path, "c.3mf", age=5)[0]], model)
    assert not projects.older([], model) and not projects.older([str(tmp_path / "gone.3mf")], model)


def test_an_unsaved_model_does_not_show_the_files_of_a_saved_one_with_its_name(tmp_path):
    box = tmp_path / "Box"
    made = _made(box, "exports/Box.3mf")
    assert projects.latest_exports(str(box), "", "Box", str(tmp_path)) == made
    assert projects.latest_exports(str(box), "", "Unnamed1", str(tmp_path)) == [], "every new model has that name"
    _made(box, "Box.FCStd")
    assert projects.latest_exports(str(box), "", "Box", str(tmp_path)) == []


def test_pictures_and_parts_the_model_is_built_from_are_no_exports(tmp_path):
    _made(tmp_path / "Box", "Box.FCStd", "references/hinge.step", "references/front.png")
    assert _latest(tmp_path / "Box", "Box.FCStd") == []
