set -x

. ../set_env.sh

# Use only Pythons installed by uv, since those are the only ones it can upgrade.
export UV_MANAGED_PYTHON=1

# Each uv release knows a fixed list of Python versions, so update uv first.
# For a new minor version, also change requires-python in pyproject.toml.
uv self update
uv python upgrade 3.13

PID_FILE=../dst-django.pid

if [ -f $PID_FILE ]; then
    kill $(cat $PID_FILE)
    sleep 3
fi

if [ -f $PID_FILE ]; then
    kill -9 $(cat $PID_FILE)
    sleep 3
fi

if [ -f $PID_FILE ]; then
    rm $PID_FILE
fi


export DJANGO_SETTINGS_MODULE="demschooltools.settings_prod"

set -e

# A venv tied to an exact patch (cpython-3.13.9-...) never picks up upgrades.
# Remove it so that a new one is created
if grep -qE '^home = .*/cpython-[0-9]+\.[0-9]+\.[0-9]+-' .venv/pyvenv.cfg; then
    rm -rf .venv
fi

uv run manage.py migrate
uv run manage.py collectstatic --noinput
# This is necessary sometimes but is annoying because you have to enter your password
# sudo uv run playwright install-deps
uv run playwright install chromium
nohup uv run --group prod gunicorn --threads 4 --pid $PID_FILE demschooltools.wsgi >> ../dst-django.log 2>&1 &
