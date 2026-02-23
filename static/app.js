let eventSource = null;
let steps = [];
let solving = false;

// Step queue for paced reveal
let pendingSteps = [];
let revealTimer = null;
const STEP_REVEAL_DELAY = 1500; // ms between step reveals

// Rate limit tracking
let remainingUses = null; // null = unknown, -1 = unlimited (dev mode)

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
    pendingSteps = [];
    if (revealTimer) {
        clearTimeout(revealTimer);
        revealTimer = null;
    }

    // Clear canvas and show placeholder
    const canvas = document.getElementById("geo-canvas");
    canvas.width = 0;
    canvas.height = 0;
    canvas.style.opacity = "1";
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
            enqueueStep(data);
        } else if (data.type === "error") {
            setStatus(`Error: ${data.message}`, "error");
            finish();
        } else if (data.type === "done") {
            // Don't finish until all queued steps are revealed
            solving = false;
            if (pendingSteps.length === 0 && !revealTimer) {
                setStatus(`Solution complete — ${steps.length} steps.`);
                finish();
            }
        }
    };

    eventSource.onerror = function () {
        if (solving) {
            setStatus("Connection lost. Try again.", "error");
        }
        finish();
    };

    // Update remaining count after request is sent
    fetchRemaining();
}

function enqueueStep(data) {
    pendingSteps.push(data);
    // Start draining if not already running
    if (!revealTimer) {
        revealNextStep();
    }
}

function revealNextStep() {
    if (pendingSteps.length === 0) {
        revealTimer = null;
        // If solver is done and queue is drained, show completion
        if (!solving) {
            setStatus(`Solution complete — ${steps.length} steps.`);
            finish();
        }
        return;
    }

    const data = pendingSteps.shift();
    addStep(data);

    // Schedule next reveal
    revealTimer = setTimeout(revealNextStep, STEP_REVEAL_DELAY);
}

function addStep(data) {
    const prevCount = steps.length > 0 ? steps[steps.length - 1].draw.length : 0;
    steps.push(data);

    const stepsList = document.getElementById("steps-list");

    // Create step card with entrance animation
    const card = document.createElement("div");
    card.className = "step-card step-entering";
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

    // Trigger entrance animation after DOM insertion
    requestAnimationFrame(() => {
        card.className = "step-card active";
    });

    // Deactivate previous cards
    const allCards = stepsList.querySelectorAll(".step-card");
    allCards.forEach((c, i) => {
        if (i < allCards.length - 1) {
            c.classList.remove("active", "step-entering");
        }
    });

    // Scroll to latest step
    card.scrollIntoView({ behavior: "smooth", block: "nearest" });

    // Render to canvas with transition
    if (data.draw && data.draw.length > 0) {
        transitionCanvas(data.draw, data.width, data.height, prevCount);
    }

    setStatus(`Step ${data.step_number}: ${data.title || ""}`, "solving");
}

function selectStep(index) {
    const step = steps[index];
    if (!step) return;

    // Highlight selected card
    const allCards = document.querySelectorAll(".step-card");
    allCards.forEach((c, i) => {
        c.className = i === index ? "step-card active" : "step-card";
    });

    // Find how many instructions were from previous steps
    const prevCount = index > 0 ? steps[index - 1].draw.length : 0;

    // Re-render canvas with highlight on this step's new elements
    if (step.draw && step.draw.length > 0) {
        transitionCanvas(step.draw, step.width, step.height, prevCount);
    }
}

function transitionCanvas(instructions, width, height, prevCount) {
    const canvas = document.getElementById("geo-canvas");

    // Fade out, render, fade in
    canvas.style.opacity = "0";
    setTimeout(() => {
        renderToCanvas(instructions, width, height, prevCount);
        canvas.style.opacity = "1";
    }, 200);
}

function renderToCanvas(instructions, width, height, prevCount) {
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

    // Clear with white background
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, width, height);

    // Draw previous elements (slightly faded)
    ctx.globalAlpha = 0.4;
    for (let i = 0; i < prevCount && i < instructions.length; i++) {
        drawInstruction(ctx, instructions[i]);
    }

    // Draw new elements (full opacity, with glow highlight)
    ctx.globalAlpha = 1.0;
    for (let i = prevCount; i < instructions.length; i++) {
        const instr = instructions[i];
        // Glow effect for new elements
        ctx.shadowColor = instr.stroke || instr.color || "#2196F3";
        ctx.shadowBlur = 8;
        drawInstruction(ctx, instr);
        ctx.shadowColor = "transparent";
        ctx.shadowBlur = 0;
    }

    // Redraw previous elements at full opacity on top (clean, no glow)
    ctx.globalAlpha = 1.0;
    for (let i = 0; i < prevCount && i < instructions.length; i++) {
        drawInstruction(ctx, instructions[i]);
    }
}

function drawInstruction(ctx, instr) {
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
    // Angles arrive pre-converted to canvas convention (degrees) from the backend.
    // Convert to radians and draw clockwise (canvas default).
    const startDeg = instr.start_angle || 0;
    const endDeg = instr.end_angle || 360;
    const startRad = startDeg * Math.PI / 180;
    const endRad = endDeg * Math.PI / 180;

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
    solving = false;

    // Re-check limit before re-enabling
    fetchRemaining().then(() => {
        if (remainingUses === 0) {
            btn.disabled = true;
            btn.textContent = "Limit reached";
        } else {
            btn.disabled = false;
            btn.textContent = "Solve";
        }
    });
}

// Rate limit helpers
async function fetchRemaining() {
    try {
        const res = await fetch("/remaining");
        const data = await res.json();
        remainingUses = data.remaining;
        updateRemainingUI();
    } catch { /* ignore */ }
}

function updateRemainingUI() {
    const btn = document.getElementById("solve-btn");
    const badge = document.getElementById("remaining-badge");

    if (remainingUses === -1) {
        // Dev mode — no limit
        badge.textContent = "dev mode";
        badge.className = "remaining-badge dev";
    } else if (remainingUses !== null) {
        badge.textContent = `${remainingUses}/${5} solves left`;
        badge.className = "remaining-badge" + (remainingUses === 0 ? " exhausted" : "");
        if (remainingUses === 0 && !solving) {
            btn.disabled = true;
            btn.textContent = "Limit reached";
        }
    }
}

// Allow Enter key to submit
document.addEventListener("DOMContentLoaded", () => {
    document.getElementById("question-input").addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
            submitQuestion();
        }
    });
    fetchRemaining();
});
