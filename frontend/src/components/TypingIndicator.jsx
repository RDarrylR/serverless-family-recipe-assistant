const TOOL_LABELS = {
    search_recipes: 'Searching recipes...',
    calculate_nutrition: 'Calculating nutrition...',
};

export default function TypingIndicator({ activeTool }) {
    const label = activeTool ? TOOL_LABELS[activeTool] : null;

    return (
        <div className="message bot" id="typing-indicator">
            <div className="message-content">
                <div className="typing-indicator">
                    <span></span><span></span><span></span>
                    {label && <span className="tool-label">{label}</span>}
                </div>
            </div>
        </div>
    );
}
