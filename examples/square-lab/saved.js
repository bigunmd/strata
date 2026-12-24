// Keep the demo's data independent of its release version and native grants.
const saved = element("saved");
const validNumber = value => typeof value === "string" && /^[0-9]{1,4}$/.test(value);
const setNumber = value => {
    field.value = value;
    field.dispatchEvent(new Event("input"));
};
element("save").onclick = async () => {
    try {
        if (!validNumber(field.value)) throw new Error("Enter a whole number first.");
        const value = field.value;
        await Strata.put("data", value);
        saved.textContent = "Saved " + value;
    } catch (error) {
        saved.textContent = error.message;
    }
};
if (element("example")) element("example").onclick = () => {
    if (!field.disabled) setNumber("42");
};
let edited = false;
field.addEventListener("input", () => { edited = true; });
Strata.ready.then(async ({restored}) => {
    if (restored) return;
    try {
        const value = await Strata.get("data");
        if (validNumber(value) && !edited && !field.disabled) {
            setNumber(value);
            saved.textContent = "Restored " + value;
        }
    } catch (error) {
        saved.textContent = error.message;
    }
});
