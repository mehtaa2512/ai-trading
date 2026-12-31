#!/bin/zsh
set -eu
unsetopt BG_NICE
cd "${0:A:h}"
if [[ ! -x .venv/bin/streamlit ]]; then
    uv sync --locked
fi
if [[ ! -f .env && ( -z ${APCA_API_KEY_ID:-} || -z ${APCA_API_SECRET_KEY:-} ) ]]; then
    read -rs 'APCA_API_KEY_ID?Alpaca paper API key ID (hidden): '
    echo
    read -rs 'APCA_API_SECRET_KEY?Alpaca paper secret (hidden): '
    echo
    export APCA_API_KEY_ID APCA_API_SECRET_KEY
fi
worker() {
    .venv/bin/python -m trading.trial "$@"
}
worker check
env -u FMP_API_KEY -u OPENAI_API_KEY -u APCA_API_KEY_ID -u APCA_API_SECRET_KEY .venv/bin/python -m streamlit run dashboard.py \
    --server.address=127.0.0.1 --server.port=8501 --server.headless=true \
    --browser.gatherUsageStats=false &
dashboard_pid=$!
trap 'kill "$dashboard_pid" 2>/dev/null || true' EXIT
ready=false
for attempt in {1..30}; do
    if ! kill -0 "$dashboard_pid" 2>/dev/null; then
        break
    fi
    if curl --noproxy '*' -fs --max-time 1 http://127.0.0.1:8501/_stcore/health | grep -qx ok; then
        ready=true
        break
    fi
    sleep 0.5
done
if [[ "$ready" == true ]]; then
    echo "Dashboard ready at http://127.0.0.1:8501"
else
    echo "Dashboard unavailable. The worker will continue. See README.md to restart the dashboard alone." >&2
fi
worker run --days "${1:-5}"
worker report
