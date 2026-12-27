"""27/12: aviso de versão nova no GitHub e atualização que não mexe nos dados do usuário."""
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from prototype import updater


def make_zip(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        for name, content in files.items():
            archive.writestr('Santtos-Farm-main/'+name, content)
    return buffer.getvalue()


class UpdaterTests(unittest.TestCase):
    def test_compares_versions_as_numbers(self):
        self.assertTrue(updater.is_newer('0.11.13', '0.11.9'))
        self.assertFalse(updater.is_newer('0.11.9', '0.11.13'))
        self.assertFalse(updater.is_newer('0.11.13', '0.11.13'))
        self.assertFalse(updater.is_newer(None, '0.11.13'))

    def test_reads_remote_version_and_survives_no_internet(self):
        ok = lambda url, limit, timeout: b'__version__ = "0.12.0"\n__addon_version__ = "0.7.35"'
        self.assertEqual(updater.remote_version(fetch=ok), '0.12.0')
        def offline(url, limit, timeout):
            raise OSError('sem internet')
        self.assertIsNone(updater.remote_version(fetch=offline))

    def test_update_keeps_user_data_and_backs_up_changed_files(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root/'prototype').mkdir(); (root/'data'/'rotas').mkdir(parents=True)
            (root/'prototype'/'__init__.py').write_text('__version__ = "0.11.13"')
            (root/'prototype'/'grind.py').write_text('velho')
            (root/'data'/'profile.json').write_text('meu perfil')
            (root/'meu-arquivo.txt').write_text('fica')
            data = make_zip({'prototype/__init__.py': '__version__ = "0.12.0"', 'prototype/grind.py': 'novo',
                             'prototype/updater.py': 'x', 'data/profile.json': 'perfil do outro',
                             'data/rotas/rota-1.json': '{}', '../fora.txt': 'mal', '.venv/x': 'y',
                             'prototype/__pycache__/a.pyc': 'z'})
            changed, added, failed = updater.apply_zip(root, data, '0.11.13')
            self.assertEqual((changed, added, failed), (2, 1, []))
            self.assertEqual((root/'prototype'/'grind.py').read_text(), 'novo')
            self.assertEqual((root/'data'/'profile.json').read_text(), 'meu perfil')
            self.assertFalse((root/'data'/'rotas'/'rota-1.json').exists())
            self.assertFalse((root.parent/'fora.txt').exists())
            self.assertFalse((root/'.venv').exists())
            self.assertEqual((root/'meu-arquivo.txt').read_text(), 'fica')
            self.assertEqual((root/'backup-atualizacao'/'0.11.13'/'prototype'/'grind.py').read_text(), 'velho')

    def test_refuses_a_zip_that_is_not_the_app(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):
                updater.apply_zip(folder, make_zip({'leia.txt': 'oi'}), '0.1')


if __name__ == '__main__':
    unittest.main()
