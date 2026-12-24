const element = id => document.getElementById(id);
const field = element("number"), web = element("web"), cpu = element("cpu");
const result = element("result"), statusLine = element("status");

async function calculate(native, restored = null) {
    result.value = "—";
    if (!/^[0-9]{1,4}$/.test(field.value)) {
        statusLine.textContent = "Enter a whole number from 0 to 9,999.";
        return;
    }
    const n = Number(field.value);
    web.disabled = cpu.disabled = field.disabled = true;
    try {
        statusLine.textContent = native ? "Waiting for Strata…" : "Calculating…";
        if (native) {
            const bytes = await (restored || Strata.run("square", field.value + "\n"));
            result.value = new TextDecoder().decode(bytes).trim();
        } else result.value = String(n * n);
        statusLine.textContent = native ? "Native CPU · Rattle" : "Web · JavaScript";
    } catch (error) {
        statusLine.textContent = error.message;
    } finally {
        web.disabled = field.disabled = false;
        cpu.disabled = !(await Strata.ready).supported;
    }
}

field.oninput = () => { result.value = "—"; statusLine.textContent = "Ready"; };
web.onclick = () => calculate(false);
cpu.onclick = () => calculate(true);
Strata.ready.then(({supported, restored}) => {
    cpu.disabled = !supported;
    if (restored) {
        field.value = restored.input.trim();
        calculate(true, restored.result);
    }
});
