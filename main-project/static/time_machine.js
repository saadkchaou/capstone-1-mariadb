const articleSelect = document.querySelector("#article-select");
const lookupDate = document.querySelector("#lookup-date");

articleSelect.addEventListener("change", () => {
    const { start, end } = articleSelect.selectedOptions[0].dataset;
    lookupDate.value = start.slice(0, 19);
    for (const [id, timestamp] of [["coverage-start", start], ["coverage-end", end]]) {
        const time = document.getElementById(id);
        time.dateTime = timestamp;
        time.textContent = timestamp.replace("T", " ").replace(/Z$/, "");
    }
    document.getElementById("coverage").hidden = false;
    const previousResult = document.getElementById("lookup-result");
    if (previousResult) previousResult.hidden = true;
    document.getElementById("lookup-prompt").hidden = false;
});
