import re
from importlib.resources import files

from goal_tracker import theme


def _data(name):
    return (files("goal_tracker") / "data" / name).read_text(encoding="utf-8")


def test_build_css_order():
    css = theme.build_css("FALLBACK", "MATUGEN", "STYLE")
    assert css.index("FALLBACK") < css.index("MATUGEN") < css.index("STYLE")


def test_build_css_without_matugen():
    css = theme.build_css("FALLBACK", None, "STYLE")
    assert "@import" not in css
    assert "FALLBACK" in css and "STYLE" in css


def test_every_colour_used_is_defined():
    style = _data("style.css")
    used = set(re.findall(r"@([a-z0-9_]+)", re.sub(r"@define-color", "", style)))
    defined = set(re.findall(r"@define-color\s+([a-z0-9_]+)", _data("fallback-colors.css")))
    assert used
    assert used <= defined, used - defined


def test_migrate_user_css_backs_up_gtk3_file(tmp_path):
    p = tmp_path / "style.css"
    p.write_text("old gtk3")
    new = theme.migrate_user_css(p)
    assert new == tmp_path / "style.css.gtk3-backup"
    assert new.read_text() == "old gtk3"
    assert not p.exists()
    assert theme.migrate_user_css(p) is None


def test_migrate_user_css_backup_name_taken(tmp_path):
    p = tmp_path / "style.css"
    (tmp_path / "style.css.gtk3-backup").write_text("x")
    p.write_text("old")
    assert theme.migrate_user_css(p) == tmp_path / "style.css.gtk3-backup-2"


def test_migrate_user_css_keeps_marked_file(tmp_path):
    p = tmp_path / "style.css"
    p.write_text(theme.STYLE_MARKER + "\n.x{}")
    assert theme.migrate_user_css(p) is None
    assert p.exists()


def test_read_css_sources_ignores_unmarked_user_css(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    (tmp_path / "cfg" / "goal-tracker").mkdir(parents=True)
    (tmp_path / "cfg" / "goal-tracker" / "style.css").write_text("OLDGTK3")
    fallback, matugen, style = theme.read_css_sources()
    assert matugen is None
    assert "OLDGTK3" not in style
    assert style == _data("style.css")
    assert "@define-color" in fallback


def test_read_css_sources_uses_marked_user_css_and_matugen(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    (tmp_path / "cfg" / "goal-tracker").mkdir(parents=True)
    mine = theme.STYLE_MARKER + "\n.mine{}"
    (tmp_path / "cfg" / "goal-tracker" / "style.css").write_text(mine)
    (tmp_path / "cache" / "matugen").mkdir(parents=True)
    (tmp_path / "cache" / "matugen" / "gtk-theme.css").write_text("MATUGEN")
    assert theme.read_css_sources()[1:] == ("MATUGEN", mine)


def test_matugen_path_respects_xdg_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    assert theme.matugen_path() == tmp_path / "matugen" / "gtk-theme.css"


def test_migrate_user_css_leaves_symlink_alone(tmp_path):
    target = tmp_path / "store-style.css"
    target.write_text("old gtk3")
    link = tmp_path / "style.css"
    link.symlink_to(target)
    assert theme.migrate_user_css(link) is None
    assert link.is_symlink() and not (tmp_path / "style.css.gtk3-backup").exists()
    assert theme.legacy_user_css_is_symlink(link)


def test_legacy_user_css_is_symlink_cases(tmp_path):
    marked = tmp_path / "marked.css"
    marked.write_text(theme.STYLE_MARKER + "\n.x{}")
    link = tmp_path / "style.css"
    link.symlink_to(marked)
    assert not theme.legacy_user_css_is_symlink(link)  # marked: fine
    plain = tmp_path / "plain.css"
    plain.write_text("old")
    assert not theme.legacy_user_css_is_symlink(plain)  # regular file: migrated instead
    assert not theme.legacy_user_css_is_symlink(tmp_path / "missing.css")
    dangling = tmp_path / "dangling.css"
    dangling.symlink_to(tmp_path / "nowhere")
    assert not theme.legacy_user_css_is_symlink(dangling)
    assert theme.migrate_user_css(dangling) is None
