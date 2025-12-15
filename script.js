document.addEventListener('DOMContentLoaded', () => {
    // Inputs
    const midRaw = document.getElementById('mid-raw');
    const midAvg = document.getElementById('mid-avg');
    const finRaw = document.getElementById('fin-raw');
    const finAvg = document.getElementById('fin-avg');
    const calcBtn = document.getElementById('calc-btn');

    // Influence elements
    const influenceTarget = document.getElementById('influence-target');
    const influenceType = document.getElementById('influence-type');
    const influenceOutput = document.getElementById('influence-output');

    // --- Core Calculation Logic ---
    calcBtn.addEventListener('click', () => {
        const mr = parseFloat(midRaw.value);
        const ma = parseFloat(midAvg.value);
        const fr = parseFloat(finRaw.value);
        const fa = parseFloat(finAvg.value);

        // Formula: MidRaw / MidAvg = FinRaw / FinAvg
        // We need 3 values to find the 4th.
        
        let filledCount = 0;
        if (!isNaN(mr)) filledCount++;
        if (!isNaN(ma)) filledCount++;
        if (!isNaN(fr)) filledCount++;
        if (!isNaN(fa)) filledCount++;

        if (filledCount < 3) {
            alert("少なくとも3つの値を入力してください。");
            return;
        }

        // Logic to calculate the missing one
        // Case 1: Missing FinRaw (Most common) -> mr/ma * fa
        if (!isNaN(mr) && !isNaN(ma) && !isNaN(fa) && isNaN(fr)) {
            const result = (mr / ma) * fa;
            finRaw.value = Math.ceil(result); // Round up
        }
        // Case 2: Missing FinAvg -> fr / (mr / ma) = fr * ma / mr
        else if (!isNaN(mr) && !isNaN(ma) && !isNaN(fr) && isNaN(fa)) {
            const result = (fr * ma) / mr;
            finAvg.value = Math.ceil(result);
        }
        // Case 3: Missing MidRaw -> (fr / fa) * ma
        else if (!isNaN(fr) && !isNaN(fa) && !isNaN(ma) && isNaN(mr)) {
            const result = (fr / fa) * ma;
            midRaw.value = Math.ceil(result);
        }
        // Case 4: Missing MidAvg -> mr / (fr / fa) = mr * fa / fr
        else if (!isNaN(mr) && !isNaN(fr) && !isNaN(fa) && isNaN(ma)) {
            const result = (mr * fa) / fr;
            midAvg.value = Math.ceil(result);
        } 
        
        // After calculation, update influence if needed
        updateInfluence();
    });

    // --- Influence Logic ---
    function updateInfluence() {
        const target = influenceTarget.value; // 'mid' or 'fin'
        const type = influenceType.value;     // 'none', 'absence', 'suspension'
        
        let sourceValue = 0;
        
        if (target === 'mid') {
            sourceValue = parseFloat(midRaw.value);
        } else {
            sourceValue = parseFloat(finRaw.value);
        }

        if (isNaN(sourceValue) || type === 'none') {
            influenceOutput.textContent = '---';
            return;
        }

        let multiplier = 1;
        if (type === 'absence') {
            multiplier = 0.8;
        } else if (type === 'suspension') {
            multiplier = 0.9;
        }

        const result = Math.ceil(sourceValue * multiplier); // Round up here too? User said "decimal adjustment", usually means round up in this context based on "Note: Round up decimals" instruction for main calc.
        
        // To be safe and precise with the request "小数点以下は繰り上げ表記" (Round up decimals) 
        // usually implies Math.ceil.
        influenceOutput.textContent = result;
    }

    // Add listeners to influence inputs to auto-update if values exist
    influenceTarget.addEventListener('change', updateInfluence);
    influenceType.addEventListener('change', updateInfluence);
    
    // Also update if inputs change manually (optional, but good UX)
    [midRaw, midAvg, finRaw, finAvg].forEach(input => {
        input.addEventListener('input', updateInfluence);
    });
});
