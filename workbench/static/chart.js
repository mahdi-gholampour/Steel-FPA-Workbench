"use strict";

const canvas = document.getElementById("cash-chart");
if (canvas) {
    const ctx = canvas.getContext("2d");
    const floor = Number(canvas.dataset.floor);
    const days = Number(canvas.dataset.days);
    const lines = [
        ["defer", "#657587", [4, 4]],
        ["cash", "#217857", []],
        ["credit", "#a9523f", []],
    ].map(([name, color, dash]) => ({
        color,
        dash,
        points: canvas.dataset[name].split("|").map((pair) => pair.split(",").map(Number)),
    }));

    const format = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 });
    const minimum = Math.min(0, ...lines.flatMap(({ points }) => points.map((point) => point[1])));
    const maximum = Math.max(100, floor, ...lines.flatMap(({ points }) => points.map((point) => point[1])));
    const step = 10 ** Math.floor(Math.log10((maximum - minimum) / 4));
    const top = Math.ceil(maximum / step) * step;
    const bottom = Math.floor(minimum / step) * step;

    function drawCash() {
        const { width, height } = canvas.getBoundingClientRect();
        const scale = window.devicePixelRatio || 1;
        canvas.width = Math.round(width * scale);
        canvas.height = Math.round(height * scale);
        ctx.scale(scale, scale);
        const left = 51;
        const right = width - 18;
        const base = height - 31;
        const x = (day) => left + day * (right - left) / days;
        const y = (value) => base - (value - bottom) * (base - 12) / (top - bottom);
        ctx.font = "11px system-ui, sans-serif";
        ctx.fillStyle = "#536359";
        ctx.textBaseline = "middle";
        ctx.textAlign = "right";
        const tick = step * Math.max(1, Math.ceil((top - bottom) / (step * 5)));
        for (let value = bottom; value <= top; value += tick) {
            ctx.beginPath();
            ctx.lineWidth = 1;
            ctx.strokeStyle = "#e3e1d7";
            ctx.moveTo(left, y(value));
            ctx.lineTo(right, y(value));
            ctx.stroke();
            ctx.fillText("$" + format.format(value), left - 7, y(value));
        }
        ctx.textAlign = "center";
        for (const date of [0, 7, 14, 21, days]) {
            ctx.fillText(String(date + 1), x(date), height - 17);
        }
        ctx.strokeStyle = "#906823";
        ctx.setLineDash([6, 4]);
        ctx.beginPath();
        ctx.moveTo(left, y(floor));
        ctx.lineTo(right, y(floor));
        ctx.stroke();

        for (const { points, color, dash } of lines) {
            ctx.strokeStyle = color;
            ctx.lineWidth = 2.2;
            ctx.setLineDash(dash);
            ctx.beginPath();
            let lastBalance = points[0][1];
            ctx.moveTo(x(points[0][0]), y(lastBalance));
            for (const [date, balance] of points.slice(1)) {
                ctx.lineTo(x(date), y(lastBalance));
                ctx.lineTo(x(date), y(balance));
                lastBalance = balance;
            }
            ctx.stroke();
        }
    }

    new ResizeObserver(drawCash).observe(canvas);
}
