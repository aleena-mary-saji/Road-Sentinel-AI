// ============================================================
// Camera capture
// ============================================================
(function () {
  const video = document.getElementById("camera-video");
  const canvas = document.getElementById("camera-canvas");
  const startBtn = document.getElementById("camera-start");
  const stopBtn = document.getElementById("camera-stop");
  const captureBtn = document.getElementById("camera-capture");
  const retakeBtn = document.getElementById("camera-retake");
  const hiddenInput = document.getElementById("camera-image-data");
  const cameraForm = document.getElementById("camera-form");
  const cameraStatus = document.getElementById("camera-status");

  if (!video) return; // not on the capture page

  let stream = null;

  async function startCamera() {
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: "environment" },
        audio: false,
      });
      video.srcObject = stream;
      video.style.display = "block";
      canvas.style.display = "none";
      startBtn.hidden = true;
      if (stopBtn) stopBtn.hidden = false;
      captureBtn.hidden = false;
      retakeBtn.hidden = true;
      cameraStatus.textContent = "Live - point at the plate and capture.";
    } catch (err) {
      cameraStatus.textContent =
        "Couldn't access the camera. Check browser permissions, or use upload instead.";
    }
  }

  function stopCamera() {
    if (stream) {
      stream.getTracks().forEach((t) => t.stop());
      stream = null;
    }
    video.srcObject = null;
    video.style.display = "none";
    canvas.style.display = "none";
    startBtn.hidden = false;
    if (stopBtn) stopBtn.hidden = true;
    captureBtn.hidden = true;
    retakeBtn.hidden = true;
    hiddenInput.value = "";
    cameraStatus.textContent = "Camera is off.";
  }

  function capturePhoto() {
    const w = video.videoWidth;
    const h = video.videoHeight;
    if (!w || !h) return;

    canvas.width = w;
    canvas.height = h;
    const ctx = canvas.getContext("2d");
    ctx.drawImage(video, 0, 0, w, h);

    hiddenInput.value = canvas.toDataURL("image/jpeg", 0.92);

    video.style.display = "none";
    canvas.style.display = "block";
    captureBtn.hidden = true;
    retakeBtn.hidden = false;
    cameraStatus.textContent = "Captured. Submit to recognize, or retake.";
  }

  function retake() {
    hiddenInput.value = "";
    video.style.display = "block";
    canvas.style.display = "none";
    captureBtn.hidden = false;
    retakeBtn.hidden = true;
    cameraStatus.textContent = "Live - point at the plate and capture.";
  }

  startBtn.addEventListener("click", startCamera);
  if (stopBtn) stopBtn.addEventListener("click", stopCamera);
  captureBtn.addEventListener("click", capturePhoto);
  retakeBtn.addEventListener("click", retake);

  cameraForm.addEventListener("submit", (e) => {
    if (!hiddenInput.value) {
      e.preventDefault();
      cameraStatus.textContent = "Capture a photo first.";
    }
  });

  window.addEventListener("beforeunload", () => {
    if (stream) stream.getTracks().forEach((t) => t.stop());
  });
})();

// ============================================================
// File upload dropzone preview
// ============================================================
(function () {
  const dropzone = document.getElementById("dropzone");
  if (!dropzone) return;

  const input = document.getElementById("file-input");
  const preview = document.getElementById("file-preview");
  const promptText = document.getElementById("dropzone-prompt");
  const uploadForm = document.getElementById("upload-form");

  function showPreview(file) {
    if (!file) return;
    const reader = new FileReader();
    reader.onload = (e) => {
      preview.src = e.target.result;
      preview.style.display = "block";
      promptText.textContent = file.name;
    };
    reader.readAsDataURL(file);
  }

  dropzone.addEventListener("click", () => input.click());

  input.addEventListener("change", () => {
    if (input.files && input.files[0]) showPreview(input.files[0]);
  });

  ["dragover", "dragenter"].forEach((evt) =>
    dropzone.addEventListener(evt, (e) => {
      e.preventDefault();
      dropzone.classList.add("dragover");
    })
  );

  ["dragleave", "dragend"].forEach((evt) =>
    dropzone.addEventListener(evt, () => dropzone.classList.remove("dragover"))
  );

  dropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropzone.classList.remove("dragover");
    if (e.dataTransfer.files && e.dataTransfer.files[0]) {
      input.files = e.dataTransfer.files;
      showPreview(e.dataTransfer.files[0]);
    }
  });

  uploadForm.addEventListener("submit", (e) => {
    if (!input.files || !input.files[0]) {
      e.preventDefault();
      promptText.textContent = "Choose a file first.";
    }
  });
})();

// ============================================================
// Password visibility toggles
// ============================================================
(function () {
  const toggles = document.querySelectorAll(".password-toggle");
  toggles.forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.preventDefault();
      const inputId = btn.getAttribute("data-target");
      const input = document.getElementById(inputId);
      if (!input) return;

      const eye = btn.querySelector(".eye-icon");
      const eyeSlash = btn.querySelector(".eye-icon-slash");

      if (input.type === "password") {
        input.type = "text";
        if (eye) eye.style.display = "none";
        if (eyeSlash) eyeSlash.style.display = "block";
      } else {
        input.type = "password";
        if (eye) eye.style.display = "block";
        if (eyeSlash) eyeSlash.style.display = "none";
      }
    });
  });
})();
