"""Kivy with python-for-android's own recipe, without one of its patches: Kivy 2.3.2 has that change already, and
`patch -t` then undoes it without a word. The app would be built with `ast.Str`, which Python 3.14 no longer has. The
version is in buildozer.spec. Remove this folder once python-for-android's recipe is for Kivy 2.3.2 or newer."""

from os.path import dirname, join

from pythonforandroid.recipes import kivy as original


def full_path(patch):
    """Patches are looked for beside this file: here with the original's folder, and its condition if it has one."""
    name, *condition = patch if isinstance(patch, tuple) else (patch,)
    path = join(dirname(original.__file__), name)
    return (path, *condition) if condition else path


class KivyWithoutUndoneFix(original.KivyRecipe):
    patches = [full_path(patch) for patch in original.KivyRecipe.patches if patch != "no-ast-str.patch"]


recipe = KivyWithoutUndoneFix()
