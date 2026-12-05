"use strict";

const decisionForm = document.getElementById("decision-form");
if (decisionForm) {
    const assumptions = [...document.querySelectorAll(".assumptions-fields input")];
    const warning = document.getElementById("assumptions-warning");
    const save = document.getElementById("save-decision");

    function checkAssumptions() {
        const changed = assumptions.some((input) =>
            !input.validity.valid || input.valueAsNumber !== Number(input.defaultValue)
        );
        warning.hidden = !changed;
        save.disabled = changed;
        return changed;
    }

    for (const input of assumptions) {
        input.addEventListener("input", checkAssumptions);
        input.addEventListener("change", checkAssumptions);
    }
    decisionForm.addEventListener("submit", (event) => {
        if ((!event.submitter || event.submitter === save) && checkAssumptions()) {
            event.preventDefault();
        }
    });
    window.addEventListener("pageshow", checkAssumptions);
    checkAssumptions();
}
