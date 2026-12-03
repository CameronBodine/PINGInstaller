import os, sys
import json
import subprocess, re
import platform
import time

from pinginstaller.utils import (
    get_conda_key,
    get_mamba_or_conda,
    install_housekeeping,
    conda_env_exists,
    get_default_env_prefix,
    get_verbosity_flags,
    purge_package_cache,
    configure_short_pkgs_dir,
    warn_if_onedrive,
    _is_mamba_key,
)

home_path = os.path.expanduser('~')
PINGWIZARD_ENV_YML = (
    'https://raw.githubusercontent.com/CameronBodine/PINGWizard/main/'
    'pingwizard/conda/pingwizard.yml'
)


def _run_with_cache_recovery(conda_key, args_fmt, yml, env_name):
    """
    Run an env create/update command. Extraction failures (e.g. "remove_all:
    The directory is not empty", caused by antivirus/indexer locks on the
    package cache) are retried after purging the cache, with single-threaded
    extraction, and finally with conda instead of mamba.
    """
    attempts = [(conda_key, False), (conda_key, True)]
    if _is_mamba_key(conda_key):
        attempts.append((get_conda_key(), True))

    last_err = None
    for i, (key, safe) in enumerate(attempts):
        if i > 0:
            print(f"\nRetrying (attempt {i + 1} of {len(attempts)}) using '{key}' "
                  "after purging package cache...")
            purge_package_cache(key)
            time.sleep(3)
        env = os.environ.copy()
        if safe:
            env['MAMBA_EXTRACT_THREADS'] = '1'
        verbosity = get_verbosity_flags(key)
        cmd = args_fmt.format(key, verbosity, yml)
        try:
            subprocess.run(cmd, shell=True, check=True, env=env)
            return
        except subprocess.CalledProcessError as e:
            last_err = e
            print(f"\nCommand failed: {e}")

    raise last_err


def install(conda_key, yml, env_name='ping'):
    """
    Install a new conda environment from yml file.
    """
    try:
        # Install the ping environment from downloaded yml
        print(f"Creating '{env_name}' environment...")
        verbosity = get_verbosity_flags(conda_key)
        if verbosity:
            print(f"Verbosity enabled: {verbosity}")
        _run_with_cache_recovery(
            conda_key, '''"{}" {} env create -y --file "{}"''', yml, env_name)

        # # Install pysimplegui
        # print("Installing PySimpleGUI...")
        # subprocess.run([conda_key, 'run', '-n', env_name, 'pip', 'install', '--upgrade', 'https://github.com/CameronBodine/PINGInstaller/releases/download/utils/PySimpleGUI-5.0.8-py3-none-any.whl'], check=True)

        # List the environments
        subprocess.run('conda env list', shell=True)
        print(f"\n'{env_name}' environment created successfully!")
        
    except subprocess.CalledProcessError as e:
        print(f"\nError during installation: {e}")
        print("Please check the error messages above and try again.")
        raise
    
    return

def update(conda_key, yml, env_name='ping'):
    """
    Update an existing conda environment from yml file.
    """
    try:
        # Update the ping environment from downloaded yml
        print(f"Updating '{env_name}' environment...")
        verbosity = get_verbosity_flags(conda_key)
        if verbosity:
            print(f"Verbosity enabled: {verbosity}")
        _run_with_cache_recovery(
            conda_key, '''"{}" {} env update --file "{}" --prune -y''', yml, env_name)

        # # Install pysimplegui
        # print("Updating PySimpleGUI...")
        # subprocess.run([conda_key, 'run', '-n', env_name, 'pip', 'install', '--upgrade', '-i', 'https://github.com/CameronBodine/PINGInstaller/releases/download/utils/PySimpleGUI-5.0.8-py3-none-any.whl', 'PySimpleGUI'], check=True)

        # List the environments
        subprocess.run('conda env list', shell=True)
        print(f"\n'{env_name}' environment updated successfully!")
        
    except subprocess.CalledProcessError as e:
        print(f"\nError during update: {e}")
        print("Please check the error messages above and try again.")
        raise

    return

def update_pinginstaller():
    '''
    Called from PINGWizard prior to updating the environment
    '''
    print('Updating PINGInstaller...')

    try:
        # Get the conda key
        conda_key = get_conda_key()

        # Update pinginstaller
        subprocess.run([conda_key, 'run', '-n', 'base', 'pip', 'install', 'pinginstaller', '-U'], check=True)
        print('PINGInstaller updated successfully!')
        
    except subprocess.CalledProcessError as e:
        print(f'Warning: Failed to update PINGInstaller: {e}')
        print('Continuing anyway...')


def ensure_wizard_environment(solver='mamba'):
    """Create or update the separate PINGWizard environment."""
    conda = get_conda_key()
    info = subprocess.run([conda, 'info', '--json'], check=True,
                          capture_output=True, text=True)
    prefixes = json.loads(info.stdout)['envs']
    matches = [prefix for prefix in prefixes
               if os.path.basename(os.path.normpath(prefix)).lower() == 'pingwizard']
    if len(matches) > 1:
        raise RuntimeError('Multiple pingwizard environments found: {}'.format(', '.join(matches)))
    install_update(PINGWIZARD_ENV_YML, solver=solver)
    subprocess.run(
        [conda, 'run', '--no-capture-output', '-n', 'pingwizard',
         'python', '-m', 'pip', 'install', '--upgrade', 'pingwizard'], check=True)
    return conda


def install_update(yml, solver='mamba'):
    """
    Main function to install or update conda environment from yml file.
    Uses requested solver (mamba/conda). Defaults to mamba preference.
    """
    subprocess.run('conda env list', shell=True)

    # Get conda/mamba key based on requested solver.
    solver_name = str(solver).strip().lower() if solver is not None else 'mamba'
    if solver_name == 'conda':
        print('Using conda solver by request')
        conda_key = get_conda_key()
    else:
        # Default behavior is to prefer mamba and gracefully fall back to conda.
        conda_key = get_mamba_or_conda()

    # Avoid Windows MAX_PATH failures without needing admin rights
    configure_short_pkgs_dir()
    warn_if_onedrive(os.environ.get('CONDA_PREFIX'), home_path)

    ##############
    # Housekeeping
    install_housekeeping(conda_key)

    ##############
    # Download yml

    # Download yml if necessary
    del_yml = False
    if yml.startswith("https:") or yml.startswith("http:"):
        print("Downloading:", yml)
        from pinginstaller.download_yml import get_yml
        yml = get_yml(yml)

        print("Downloaded yml:", yml)
        del_yml = True

    ######################
    # Get environment name
    with open(yml, 'r') as f:
        for line in f:
            if line.startswith('name:'):
                env_name = line.split('name:')[-1].strip()

    ######################################
    # Install or update `ping` environment and time it
    exists = conda_env_exists(conda_key, env_name)
    env_prefix = get_default_env_prefix(env_name)
    if not exists and os.path.isdir(env_prefix):
        raise RuntimeError(
            "A folder already exists at the target conda environment path: "
            f"{env_prefix}. It is not registered as a conda environment, so "
            f"{conda_key} cannot create '{env_name}' there. Remove or rename "
            "that folder, then run the installer again."
        )

    start = time.perf_counter()
    if exists:
        print(f"Updating '{env_name}' environment ...")
        update(conda_key, yml, env_name)
        op = 'update'
    else:
        print(f"Creating '{env_name}' environment...")
        install(conda_key, yml, env_name)
        op = 'install'

    elapsed = time.perf_counter() - start
    mins = int(elapsed // 60)
    secs = int(elapsed % 60)
    print(f"\nTime to {op} environment '{env_name}': {mins}m {secs}s ({elapsed:.1f}s)")

    #########
    # Cleanup
    if del_yml:
        try:
            os.remove(yml)
        except Exception:
            pass

    #################
    # Create Shortcut
    if env_name in ('ping', 'rockmapper', 'rockmapper_torch', 'rockmapper_torch_gpu'):
        try:
            wizard_conda = ensure_wizard_environment(solver=solver_name)
            if "Windows" in platform.system():
                ending = '.bat'
            else:
                ending = '.sh'
            shortcut = os.path.join(home_path, 'PINGWizard'+ending)
            print('\n\nCreating PINGWizard shortcut at: {}'.format(shortcut))

            # subprocess.run('''"{}" run -n {} python -m pingwizard shortcut'''.format(conda_key, env_name), shell=True, check=True)
            subprocess.run([wizard_conda, 'run', '--no-capture-output', '-n', 'pingwizard',
                            'python', '-m', 'pingwizard', 'shortcut'], check=True)

            print('\n\nPINGWizard shortcut setup finished.')
        except (OSError, subprocess.CalledProcessError, ValueError, KeyError) as e:
            raise RuntimeError(
                'The utility environment was installed, but PINGWizard setup or shortcut '
                'creation failed: {}. Rerun the installer after resolving the error.'.format(e)
            ) from e


def fix_ghostvision_cpu():
    '''
    Called from PINGWizard after installing or updating the environment
    '''
    print('Fixing ghostvision for CPU...')

    try:
        # Get the conda key
        conda_key = get_conda_key()

        subprocess.run([conda_key, 'install', '-n', 'ghostvision', '-y', 'numpy<2'], check=True)
        print('GhostVision CPU fix applied successfully!')
        
    except subprocess.CalledProcessError as e:
        print(f'Warning: Failed to fix ghostvision: {e}')
        print('You may need to manually install numpy<2 in the ghostvision environment')

    return



    