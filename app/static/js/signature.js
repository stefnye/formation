/* Zone de signature (conception 6.1, E12) : Pointer Events, canvas de taille interne 600 x 200.
   Aucun appel réseau, aucun stockage : le tracé part avec le formulaire, dans le champ caché. */
(function () {
  "use strict";

  var canvas = document.getElementById("zone-signature");
  var formulaire = document.getElementById("formulaire-signature");
  var champ = document.getElementById("champ-signature");
  var effacer = document.getElementById("effacer");
  var valider = document.getElementById("valider");
  if (!canvas || !formulaire || !champ || !effacer || !valider || !canvas.getContext) {
    return;
  }

  var contexte = canvas.getContext("2d");
  contexte.lineWidth = 3;
  contexte.lineCap = "round";
  contexte.lineJoin = "round";
  contexte.strokeStyle = "#000000";

  var enCours = false;
  var dernier = null;
  var aTrace = false;

  function point(evenement) {
    var cadre = canvas.getBoundingClientRect();
    return {
      x: (evenement.clientX - cadre.left) * (canvas.width / cadre.width),
      y: (evenement.clientY - cadre.top) * (canvas.height / cadre.height)
    };
  }

  canvas.addEventListener("pointerdown", function (evenement) {
    evenement.preventDefault();
    enCours = true;
    dernier = point(evenement);
    if (canvas.setPointerCapture) {
      canvas.setPointerCapture(evenement.pointerId);
    }
  });

  canvas.addEventListener("pointermove", function (evenement) {
    if (!enCours) {
      return;
    }
    evenement.preventDefault();
    var courant = point(evenement);
    contexte.beginPath();
    contexte.moveTo(dernier.x, dernier.y);
    contexte.lineTo(courant.x, courant.y);
    contexte.stroke();
    dernier = courant;
    if (!aTrace) {
      aTrace = true;
      valider.disabled = false;
    }
  });

  function terminer() {
    enCours = false;
    dernier = null;
  }
  canvas.addEventListener("pointerup", terminer);
  canvas.addEventListener("pointercancel", terminer);

  effacer.addEventListener("click", function () {
    contexte.clearRect(0, 0, canvas.width, canvas.height);
    aTrace = false;
    valider.disabled = true;
    champ.value = "";
  });

  formulaire.addEventListener("submit", function (evenement) {
    if (!aTrace) {
      evenement.preventDefault();
      return;
    }
    champ.value = canvas.toDataURL("image/png");
    valider.disabled = true; /* un second clic n'envoie rien de plus */
  });
})();
