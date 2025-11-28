document.addEventListener('DOMContentLoaded', () => {
    const generateBtn = document.getElementById('generate-btn');
    const textInput = document.getElementById('text-input');
    const voiceSelect = document.getElementById('voice-select');
    const resultArea = document.getElementById('result-area');
    const audioPlayer = document.getElementById('audio-player');
    const downloadLink = document.getElementById('download-link');
    const btnText = generateBtn.querySelector('.btn-text');
    const loader = generateBtn.querySelector('.loader');
    const loopCheckbox = document.getElementById('loop-checkbox');
    const translationResultCard = document.getElementById('translation-result-card');
    const translationResult = document.getElementById('translation-result');

    // Update loop attribute when checkbox changes
    loopCheckbox.addEventListener('change', () => {
        audioPlayer.loop = loopCheckbox.checked;
    });

    generateBtn.addEventListener('click', async () => {
        const text = textInput.value.trim();
        if (!text) {
            alert("Please enter some text.");
            return;
        }

        // UI Loading State
        generateBtn.disabled = true;
        btnText.style.display = 'none';
        loader.style.display = 'block';
        resultArea.classList.add('hidden');
        translationResultCard.style.display = 'none';

        try {
            const formData = new FormData();
            formData.append('text', text);
            formData.append('tld', voiceSelect.value);
            formData.append('target_lang', document.getElementById('lang-select').value);

            const response = await fetch('/generate', {
                method: 'POST',
                body: formData
            });

            if (!response.ok) {
                throw new Error('Generation failed');
            }

            // Extract translation result from headers
            const translationText = response.headers.get('X-Translation-Result');
            if (translationText && translationText.trim()) {
                translationResult.value = translationText;
                translationResultCard.style.display = 'block';
            }

            const blob = await response.blob();
            const audioUrl = URL.createObjectURL(blob);

            // Update Audio Player
            audioPlayer.src = audioUrl;
            audioPlayer.loop = loopCheckbox.checked;
            downloadLink.href = audioUrl;

            // Show Result
            resultArea.classList.remove('hidden');
            audioPlayer.play();

        } catch (error) {
            console.error(error);
            alert("An error occurred while generating audio.");
        } finally {
            // Reset UI
            generateBtn.disabled = false;
            btnText.style.display = 'block';
            loader.style.display = 'none';
        }
    });
});
