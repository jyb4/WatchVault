(() => {
  const form = document.querySelector("[data-signup-form]");
  if (!form) return;

  const username = form.querySelector("#id_username");
  const password = form.querySelector("#id_password1");
  const confirm = form.querySelector("#id_password2");
  const usernameFeedback = form.querySelector("[data-username-feedback]");
  const passwordFeedback = form.querySelector("[data-password-feedback]");
  const confirmFeedback = form.querySelector("[data-confirm-feedback]");

  const setFeedback = (field, feedback, valid, message) => {
    if (!field || !feedback) return;
    field.classList.toggle("is-valid", valid);
    field.classList.toggle("is-invalid", !valid && field.value.length > 0);
    feedback.classList.toggle("is-valid", valid);
    feedback.classList.toggle("is-invalid", !valid && field.value.length > 0);
    feedback.textContent = message;
  };

  const validate = () => {
    const usernameValid = username.value.trim().length >= 3;
    setFeedback(username, usernameFeedback, usernameValid, usernameValid ? "Username looks good." : "Use at least 3 characters.");

    const passwordValid = password.value.length >= 8;
    setFeedback(password, passwordFeedback, passwordValid, passwordValid ? "Password length looks good." : "Use at least 8 characters.");

    const confirmValid = confirm.value.length > 0 && password.value === confirm.value;
    setFeedback(confirm, confirmFeedback, confirmValid, confirm.value.length ? (confirmValid ? "Passwords match." : "Passwords do not match yet.") : "Repeat your password.");
  };

  [username, password, confirm].forEach((field) => field.addEventListener("input", validate));
})();
