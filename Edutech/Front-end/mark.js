document.addEventListener("DOMContentLoaded", () => {
  const checkboxes = document.querySelectorAll("input[type=checkbox]");
  const form = document.getElementById("progressForm");
  const status = document.getElementById("statusMsg");

  // Load saved progress
  checkboxes.forEach(box => {
    const saved = localStorage.getItem(box.id);
    if (saved === "true") box.checked = true;
    box.addEventListener("change", () => {
      localStorage.setItem(box.id, box.checked);
    });
  });

  // Submit handler
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const completedSubjects = Array.from(checkboxes)
      .filter(cb => cb.checked)
      .map(cb => cb.id);

    localStorage.setItem("submittedSubjects", JSON.stringify(completedSubjects));
    status.textContent = "✅ Progress submitted successfully!";
  });
});
