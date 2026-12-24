// A single saved scenario per library. Preview pixels never enter a measurement.
let storageEnabled = false, requestNumber = 0;
const requests = new Map();

function record(slot, value) {
    return new Promise((resolve, reject) => {
        const id = ++requestNumber;
        requests.set(id, {resolve, reject});
        post({type:'storage', id, op:value === undefined ? 'get' : 'put', slot, value});
    });
}

function received(reply) {
    const pending = requests.get(reply.id);
    if (!pending) return;
    requests.delete(reply.id);
    if (reply.error) pending.reject(new Error(reply.error));
    else pending.resolve(reply.value);
}

function note(text, error=false) {
    $('saveState').textContent = text;
    $('saveState').classList.toggle('error', error);
}

function scenario() {
    const [width, steps, high, low] = model();
    return {version:1, width, steps, high, low};
}

function valid(settings) {
    if (settings?.version !== 1 || Object.keys(settings).length !== 5) return false;
    return params.every(el => {
        const n = settings[el.id];
        if (!Number.isInteger(n)) return false;
        if (el.options) return [...el.options].some(option => Number(option.value) === n);
        return n >= Number(el.min) && n <= Number(el.max) && (n - Number(el.min)) % Number(el.step) === 0;
    });
}

async function saveScenario() {
    const settings = scenario();
    if (!valid(settings)) return note('Check the scenario values.', true);
    busy = true;
    updateRows();
    note('Saving...');
    try {
        const bytes = await record('data', JSON.stringify(settings));
        note('Saved (' + bytes + ' B) - restores on open');
    } catch (error) {
        note('Save failed. ' + error.message, true);
    } finally {
        busy = false;
        updateRows();
    }
}

function cachePreview() {
    if (!storageEnabled || frames[16]?.length !== 160 * 80) return;
    const pixels = btoa(String.fromCharCode(...frames[16]));
    record('cache', JSON.stringify({settings:scenario(), pixels})).catch(() => {
        note('Preview cache unavailable. Saves still work.', true);
    });
}

async function preview() {
    const text = await record('cache');
    if (!text) return false;
    const entry = JSON.parse(text);
    if (JSON.stringify(entry.settings) !== JSON.stringify(scenario())) return false;
    const raw = atob(entry.pixels);
    if (raw.length !== 160 * 80) return false;
    frames[16] = Uint8Array.from(raw, c => c.charCodeAt(0));
    $('timeline').max = 16;
    draw(16);
    return true;
}

async function loadScenario(startup=false) {
    busy = true;
    updateRows();
    note('Reading scenario...');
    try {
        const text = await record('data');
        if (text === null) {
            note('No saved scenario yet');
            if (startup) {
                busy = false;
                return await runModes(['web']);
            }
            return;
        }
        const saved = JSON.parse(text);
        if (!valid(saved)) throw new Error();
        for (const el of params) el.value = saved[el.id];
        results = {};
        resetMap();
        $('detail').textContent = 'Run a new calculation to measure these settings.';
        note('Saved scenario loaded');
        status('Ready to run');
        try {
            if (await preview()) status('Cached preview');
        } catch {
            status('Preview unavailable - ready to run');
        }
    } catch {
        note('Cannot load this save. Settings unchanged.', true);
        if (startup) status('Ready to run');
    } finally {
        busy = false;
        updateRows();
    }
}
