// Bouton « Effacer » sous les questions facultatives du questionnaire (Q80).
// Sans JavaScript, les boutons restent masqués et la page s'envoie telle quelle.
(function () {
  "use strict";
  document.querySelectorAll("button[data-effacer]").forEach(function (bouton) {
    var groupe = bouton.closest("fieldset");
    bouton.hidden = false;
    bouton.addEventListener("click", function () {
      groupe.querySelectorAll("input[type=radio]").forEach(function (choix) {
        choix.checked = false;
      });
    });
  });
})();
