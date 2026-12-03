import unittest
import json
import os
import tempfile
from unittest import mock

from pinginstaller import Install_Update


class WizardEnvironmentTest(unittest.TestCase):
    def test_uses_environment_file_then_upgrades_wizard(self):
        with mock.patch.object(Install_Update, 'get_conda_key', return_value='conda'), \
                mock.patch.object(Install_Update, 'install_update') as install_update, \
                mock.patch.object(Install_Update.subprocess, 'run') as run:
            run.return_value.stdout = json.dumps({'envs': []})
            self.assertEqual(Install_Update.ensure_wizard_environment(), 'conda')
        install_update.assert_called_once_with(
            Install_Update.PINGWIZARD_ENV_YML, solver='mamba')
        self.assertEqual(run.call_args.args[0], [
            'conda', 'run', '--no-capture-output', '-n', 'pingwizard',
            'python', '-m', 'pip', 'install', '--upgrade', 'pingwizard'])
        self.assertTrue(all(call.kwargs['check'] for call in run.call_args_list))

    def test_existing_wizard_environment_is_updated_from_environment_file(self):
        with mock.patch.object(Install_Update, 'get_conda_key', return_value='conda'), \
                mock.patch.object(Install_Update, 'install_update') as install_update, \
                mock.patch.object(Install_Update.subprocess, 'run') as run:
            run.return_value.stdout = json.dumps({'envs': [r'Z:\conda\envs\pingwizard']})
            Install_Update.ensure_wizard_environment()
        install_update.assert_called_once_with(
            Install_Update.PINGWIZARD_ENV_YML, solver='mamba')
        self.assertEqual(run.call_count, 2)
        self.assertEqual(run.call_args.args[0][1], 'run')

    def test_multiple_wizard_environments_are_not_modified(self):
        with mock.patch.object(Install_Update, 'get_conda_key', return_value='conda'), \
                mock.patch.object(Install_Update.subprocess, 'run') as run:
            run.return_value.stdout = json.dumps({'envs': [
                r'Z:\one\envs\pingwizard', r'Z:\two\envs\pingwizard']})
            with self.assertRaisesRegex(RuntimeError, 'Multiple pingwizard'):
                Install_Update.ensure_wizard_environment()
        self.assertEqual(run.call_count, 1)

    def test_setup_is_triggered_only_for_supported_utilities(self):
        for name in ('ping', 'rockmapper_torch', 'rockmapper_torch_gpu', 'other'):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as directory:
                path = os.path.join(directory, 'env.yml')
                with open(path, 'w', encoding='utf-8') as file:
                    file.write('name: {}\n'.format(name))
                with mock.patch.object(Install_Update, 'get_mamba_or_conda', return_value='mamba'), \
                        mock.patch.object(Install_Update, 'install_housekeeping'), \
                        mock.patch.object(Install_Update, 'configure_short_pkgs_dir'), \
                        mock.patch.object(Install_Update, 'warn_if_onedrive'), \
                        mock.patch.object(Install_Update, 'conda_env_exists', return_value=False), \
                        mock.patch.object(Install_Update, 'get_default_env_prefix', return_value=os.path.join(directory, 'new')), \
                        mock.patch.object(Install_Update, 'install'), \
                        mock.patch.object(Install_Update, 'ensure_wizard_environment', return_value='conda') as setup, \
                        mock.patch.object(Install_Update.subprocess, 'run') as run:
                    Install_Update.install_update(path)
                self.assertEqual(setup.called, name != 'other')
                if name != 'other':
                    setup.assert_called_once_with(solver='mamba')
                if name != 'other':
                    self.assertIn(mock.call(
                        ['conda', 'run', '--no-capture-output', '-n', 'pingwizard',
                         'python', '-m', 'pingwizard', 'shortcut'], check=True),
                        run.call_args_list)


if __name__ == '__main__':
    unittest.main()
