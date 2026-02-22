let eventSource = null;
let steps = [];
let solving = false;

function setStatus(text, type = "") {
    const bar = document.getElementById("status-bar");
    bar.textContent = text;
    bar.className = "status-bar" + (type ? ` ${type}` : "");
}

function submitQuestion() {
    const input = document.getElementById("question-input");
    const question = input.value.trim();
    if (!question) return;

    // Reset UI
    const stepsList = document.getElementById("steps-list");
    const svgContainer = document.getElementById("svg-container");
    stepsList.innerHTML = "";
    svgContainer.innerHTML = '<p class="placeholder-text">Waiting for first step...</p>';
    steps = [];

    // Disable input during solving
    const btn = document.getElementById("solve-btn");
    btn.disabled = true;
    btn.textContent = "Solving...";
    solving = true;
    setStatus("Solving... this may take a moment.", "solving");

    // Close any existing connection
    if (eventSource) {
        eventSource.close();
    }

    // Start SSE connection
    const url = `/solve?q=${encodeURIComponent(question)}`;
    eventSource = new EventSource(url);

    eventSource.onmessage = function (event) {
        const data = JSON.parse(event.data);

        if (data.type === "step") {
            addStep(data);
        } else if (data.type === "error") {
            setStatus(`Error: ${data.message}`, "error");
            finish();
        } else if (data.type === "done") {
            solving = false;
            setStatus(`Solution complete — ${steps.length} steps.`);
            finish();
        }
    };

    eventSource.onerror = function () {
        if (solving) {
            setStatus("Connection lost. Try again.", "error");
        }
        finish();
    };
}

function addStep(data) {
    steps.push(data);

    const stepsList = document.getElementById("steps-list");

    // Create step card
    const card = document.createElement("div");
    card.className = "step-card active";
    card.dataset.index = steps.length - 1;
    card.onclick = () => selectStep(steps.length - 1);

    const numberEl = document.createElement("div");
    numberEl.className = "step-number";
    numberEl.textContent = `Step ${data.step_number}`;
    card.appendChild(numberEl);

    if (data.title) {
        const titleEl = document.createElement("div");
        titleEl.className = "step-title";
        titleEl.textContent = data.title;
        card.appendChild(titleEl);
    }

    const textEl = document.createElement("div");
    textEl.className = "step-text";
    textEl.textContent = data.text;
    card.appendChild(textEl);
    stepsList.appendChild(card);

    // Deactivate previous cards
    const allCards = stepsList.querySelectorAll(".step-card");
    allCards.forEach((c, i) => {
        c.className = i === allCards.length - 1 ? "step-card active" : "step-card";
    });

    // Scroll to latest step
    card.scrollIntoView({ behavior: "smooth", block: "nearest" });

    // Update SVG
    if (data.svg) {
        updateSVG(data.svg);
    }

    setStatus(`Step ${data.step_number} received...`, "solving");
}

function selectStep(index) {
    const step = steps[index];
    if (!step) return;

    // Highlight selected card
    const allCards = document.querySelectorAll(".step-card");
    allCards.forEach((c, i) => {
        c.className = i === index ? "step-card active" : "step-card";
    });

    // Show SVG for that step
    if (step.svg) {
        updateSVG(step.svg);
    }
}

function sanitizeSVG(svgString) {
    const parser = new DOMParser();
    const doc = parser.parseFromString(svgString, "image/svg+xml");
    const svg = doc.documentElement;

    // Remove dangerous elements
    const dangerous = svg.querySelectorAll("script, foreignObject, iframe, embed, object");
    dangerous.forEach(el => el.remove());

    // Remove event handler attributes from all elements
    const allElements = svg.querySelectorAll("*");
    allElements.forEach(el => {
        for (const attr of [...el.attributes]) {
            if (attr.name.startsWith("on") || attr.value.startsWith("javascript:")) {
                el.removeAttribute(attr.name);
            }
        }
    });

    return svg.outerHTML;
}

function updateSVG(svgString) {
    const container = document.getElementById("svg-container");
    container.innerHTML = sanitizeSVG(svgString);
}

function finish() {
    if (eventSource) {
        eventSource.close();
        eventSource = null;
    }
    const btn = document.getElementById("solve-btn");
    btn.disabled = false;
    btn.textContent = "Solve";
}

// Allow Enter key to submit
document.addEventListener("DOMContentLoaded", () => {
    document.getElementById("question-input").addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
            submitQuestion();
        }
    });
});
