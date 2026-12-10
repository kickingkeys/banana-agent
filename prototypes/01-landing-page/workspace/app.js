document.addEventListener("DOMContentLoaded", () => {
    const btn = document.getElementById("test-btn") ||
document.querySelector("button");
    const status = document.getElementById("status") ||
document.querySelector(".status");
    const steps = [
      { id: "s1", msg: "Step 1: Capturing screenshot & analyzing task..." },
      { id: "s2", msg: "Step 2: Generating visual code modifications..." },
      { id: "s3", msg: "Step 3: Running terminal commands via OCR..." },
      { id: "s4", msg: "Step 4: Verifying browser preview & loop complete!" }
    ];

    if (!btn || !status) return;

    btn.addEventListener("click", () => {
        btn.disabled = true;
        let i = 0;

        function runStep() {
            steps.forEach(s => {
                const el = document.getElementById(s.id);
                if (el) el.classList.remove("active");
            });

            if (i < steps.length) {
                const step = steps[i];
                const el = document.getElementById(step.id);
                if (el) el.classList.add("active");
                status.textContent = "Status: " + step.msg;
                i++;
                setTimeout(runStep, 1000);
            } else {
                btn.disabled = false;
                status.textContent = "Status: Loop finished successfully!";
            }
        }

        runStep();
    });
});
