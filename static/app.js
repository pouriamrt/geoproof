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
    stepsList.innerHTML = "";
    steps = [];

    // Clear canvas and show placeholder
    const canvas = document.getElementById("geo-canvas");
    canvas.width = 0;
    canvas.height = 0;
    document.getElementById("canvas-placeholder").style.display = "";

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

    // Render to canvas
    if (data.draw && data.draw.length > 0) {
        renderToCanvas(data.draw, data.width, data.height);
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

    // Re-render canvas for that step
    if (step.draw && step.draw.length > 0) {
        renderToCanvas(step.draw, step.width, step.height);
    }
}

function renderToCanvas(instructions, width, height) {
    const canvas = document.getElementById("geo-canvas");
    const placeholder = document.getElementById("canvas-placeholder");
    placeholder.style.display = "none";

    // Set canvas size (use devicePixelRatio for sharp rendering on HiDPI)
    const dpr = window.devicePixelRatio || 1;
    canvas.width = width * dpr;
    canvas.height = height * dpr;
    canvas.style.width = width + "px";
    canvas.style.height = height + "px";

    const ctx = canvas.getContext("2d");
    ctx.scale(dpr, dpr);

    // Clear
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, width, height);

    // Draw each instruction
    for (const instr of instructions) {
        switch (instr.type) {
            case "polygon":
                drawPolygon(ctx, instr);
                break;
            case "point":
                drawPoint(ctx, instr);
                break;
            case "line":
                drawLine(ctx, instr);
                break;
            case "arc":
                drawArc(ctx, instr);
                break;
            case "circle":
                drawCircle(ctx, instr);
                break;
        }
    }
}

function drawPolygon(ctx, instr) {
    const pts = instr.points || [];
    if (pts.length < 2) return;

    ctx.beginPath();
    ctx.moveTo(pts[0][0], pts[0][1]);
    for (let i = 1; i < pts.length; i++) {
        ctx.lineTo(pts[i][0], pts[i][1]);
    }
    ctx.closePath();

    if (instr.fill && instr.fill !== "none") {
        ctx.fillStyle = instr.fill;
        ctx.fill();
    }
    ctx.strokeStyle = instr.stroke || "#333333";
    ctx.lineWidth = instr.stroke_width || 2;
    ctx.stroke();
}

function drawPoint(ctx, instr) {
    const [x, y] = instr.pos || [0, 0];
    const color = instr.color || "#333333";
    const radius = 4;

    // Dot
    ctx.beginPath();
    ctx.arc(x, y, radius, 0, Math.PI * 2);
    ctx.fillStyle = color;
    ctx.fill();

    // Label
    if (instr.label) {
        ctx.font = "bold 14px -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif";
        ctx.fillStyle = "#333333";
        ctx.textBaseline = "bottom";
        ctx.fillText(instr.label, x + 8, y - 6);
    }
}

function drawLine(ctx, instr) {
    const [x1, y1] = instr.from || [0, 0];
    const [x2, y2] = instr.to || [0, 0];

    ctx.beginPath();
    ctx.moveTo(x1, y1);
    ctx.lineTo(x2, y2);
    ctx.strokeStyle = instr.stroke || "#333333";
    ctx.lineWidth = instr.stroke_width || 1.5;
    ctx.stroke();
}

function drawArc(ctx, instr) {
    const [cx, cy] = instr.center || [0, 0];
    const r = instr.radius || 20;
    // Angles from solver are in degrees; canvas needs radians.
    // Y-axis is flipped in pixel coords, so negate angles and swap start/end.
    const startDeg = instr.start_angle || 0;
    const endDeg = instr.end_angle || 360;
    const startRad = -endDeg * Math.PI / 180;
    const endRad = -startDeg * Math.PI / 180;

    ctx.beginPath();
    ctx.arc(cx, cy, r, startRad, endRad);
    ctx.strokeStyle = instr.stroke || "#F44336";
    ctx.lineWidth = instr.stroke_width || 1.5;
    ctx.stroke();
}

function drawCircle(ctx, instr) {
    const [cx, cy] = instr.center || [0, 0];
    const r = instr.radius || 10;

    ctx.beginPath();
    ctx.arc(cx, cy, r, 0, Math.PI * 2);

    if (instr.fill && instr.fill !== "none") {
        ctx.fillStyle = instr.fill;
        ctx.fill();
    }
    ctx.strokeStyle = instr.stroke || "#333333";
    ctx.lineWidth = instr.stroke_width || 1.5;
    ctx.stroke();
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
