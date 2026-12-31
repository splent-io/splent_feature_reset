// Says that the two passwords differ on the field itself, before the form is
// sent. The server checks it again. The button stays on: one that is off
// without a word leaves the reader guessing.
document.addEventListener('DOMContentLoaded', function () {
    var form = document.getElementById('reset_password_form');
    if (!form) {
        return;
    }
    var password = document.getElementById('password');
    var confirmation = document.getElementById('confirm_password');

    function compare() {
        var differ = confirmation.value && password.value !== confirmation.value;
        confirmation.setCustomValidity(differ ? confirmation.dataset.mismatch : '');
    }

    password.addEventListener('input', compare);
    confirmation.addEventListener('input', compare);
});
