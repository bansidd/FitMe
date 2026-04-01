/**
 * FitMe Chat — WebSocket chat with the AI fitness coach
 */

let ws = null;
let currentSessionId = null;

// Initialize on page load
document.addEventListener('DOMContentLoaded', function() {
    currentSessionId = generateSessionId();
    loadSessions();
    connectWebSocket();
    autoResizeTextarea();
});

function generateSessionId() {
    return 'session-' + Date.now() + '-' + Math.random().toString(36).substr(2, 9);
}

function connectWebSocket() {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${protocol}//${window.location.host}/chat/ws`;

    ws = new WebSocket(wsUrl);

    ws.onopen = function() {
        console.log('WebSocket connected');
    };

    ws.onmessage = function(event) {
        const data = JSON.parse(event.data);
        handleWSMessage(data);
    };

    ws.onclose = function() {
        console.log('WebSocket disconnected. Reconnecting in 3s...');
        setTimeout(connectWebSocket, 3000);
    };

    ws.onerror = function(error) {
        console.error('WebSocket error:', error);
    };
}

function handleWSMessage(data) {
    switch (data.type) {
        case 'stream':
            appendToCurrentAssistantMessage(data.content);
            break;
        case 'end':
            finalizeAssistantMessage(data.content);
            break;
        case 'error':
            showError(data.content);
            break;
    }
}

// --- Message Handling ---

function sendMessage(e) {
    e.preventDefault();

    const input = document.getElementById('chat-input');
    const message = input.value.trim();

    if (!message || !ws || ws.readyState !== WebSocket.OPEN) return;

    // Remove welcome message
    const welcome = document.querySelector('.welcome-message');
    if (welcome) welcome.remove();

    // Add user message to UI
    addMessage('user', message);

    // Send via WebSocket
    ws.send(JSON.stringify({
        message: message,
        session_id: currentSessionId,
    }));

    // Clear input
    input.value = '';
    input.style.height = 'auto';

    // Show typing indicator
    showTypingIndicator();

    // Disable send button
    document.getElementById('send-btn').disabled = true;
}

function sendSuggestion(chip) {
    const input = document.getElementById('chat-input');
    input.value = chip.textContent;
    sendMessage(new Event('submit'));
}

function addMessage(role, content) {
    const container = document.getElementById('chat-messages');
    const msgDiv = document.createElement('div');
    msgDiv.className = `message message-${role}`;

    const avatar = role === 'user' ? 'U' : 'FM';
    msgDiv.innerHTML = `
        <div class="message-avatar">${avatar}</div>
        <div class="message-content">${role === 'user' ? escapeHtml(content) : formatMarkdown(content)}</div>
    `;

    container.appendChild(msgDiv);
    scrollToBottom();
}

function appendToCurrentAssistantMessage(chunk) {
    // Remove typing indicator
    removeTypingIndicator();

    let currentMsg = document.querySelector('.message-assistant.streaming');

    if (!currentMsg) {
        // Create new assistant message
        const container = document.getElementById('chat-messages');
        currentMsg = document.createElement('div');
        currentMsg.className = 'message message-assistant streaming';
        currentMsg.setAttribute('data-raw', '');
        currentMsg.innerHTML = `
            <div class="message-avatar">FM</div>
            <div class="message-content"></div>
        `;
        container.appendChild(currentMsg);
    }

    // Append raw content and re-render
    const raw = currentMsg.getAttribute('data-raw') + chunk;
    currentMsg.setAttribute('data-raw', raw);
    currentMsg.querySelector('.message-content').innerHTML = formatMarkdown(raw);

    scrollToBottom();
}

function finalizeAssistantMessage(fullContent) {
    removeTypingIndicator();

    const currentMsg = document.querySelector('.message-assistant.streaming');
    if (currentMsg) {
        currentMsg.classList.remove('streaming');
        currentMsg.removeAttribute('data-raw');
        currentMsg.querySelector('.message-content').innerHTML = formatMarkdown(fullContent);
    }

    // Re-enable send button
    document.getElementById('send-btn').disabled = false;

    scrollToBottom();
}

function showError(errorMsg) {
    removeTypingIndicator();

    const container = document.getElementById('chat-messages');
    const errDiv = document.createElement('div');
    errDiv.className = 'message message-assistant';
    errDiv.innerHTML = `
        <div class="message-avatar">FM</div>
        <div class="message-content" style="border-color: var(--danger); color: var(--danger);">
            Error: ${escapeHtml(errorMsg)}
        </div>
    `;
    container.appendChild(errDiv);

    document.getElementById('send-btn').disabled = false;
    scrollToBottom();
}

// --- Typing Indicator ---

function showTypingIndicator() {
    removeTypingIndicator(); // Remove any existing

    const container = document.getElementById('chat-messages');
    const indicator = document.createElement('div');
    indicator.className = 'message message-assistant typing-msg';
    indicator.innerHTML = `
        <div class="message-avatar">FM</div>
        <div class="message-content">
            <div class="typing-indicator">
                <span></span><span></span><span></span>
            </div>
        </div>
    `;
    container.appendChild(indicator);
    scrollToBottom();
}

function removeTypingIndicator() {
    const indicator = document.querySelector('.typing-msg');
    if (indicator) indicator.remove();
}

// --- Sessions ---

async function loadSessions() {
    try {
        const resp = await fetch('/chat/sessions');
        const data = await resp.json();

        const list = document.getElementById('session-list');
        if (data.sessions && data.sessions.length > 0) {
            list.innerHTML = data.sessions.map(s => `
                <div class="session-item ${s.session_id === currentSessionId ? 'active' : ''}"
                     style="display:flex;justify-content:space-between;align-items:center;"
                     data-session-id="${s.session_id}">
                    <div class="session-info" style="flex:1;cursor:pointer;">
                        <div style="font-weight:500;">${formatDate(s.started_at)}</div>
                        <div style="font-size:0.75rem;color:var(--text-muted);">${s.message_count} messages</div>
                    </div>
                    <button class="session-delete-btn" data-delete-id="${s.session_id}" title="Delete">&times;</button>
                </div>
            `).join('');

            // Attach click handlers via event delegation
            list.querySelectorAll('.session-info').forEach(el => {
                el.addEventListener('click', () => {
                    switchSession(el.closest('.session-item').dataset.sessionId);
                });
            });
            list.querySelectorAll('.session-delete-btn').forEach(btn => {
                btn.addEventListener('click', (e) => {
                    e.stopPropagation();
                    deleteSession(btn.dataset.deleteId);
                });
            });
        } else {
            list.innerHTML = '<p class="text-muted" style="padding:0.5rem;font-size:0.8125rem;">No previous chats</p>';
        }
    } catch(e) {
        console.error('Failed to load sessions:', e);
    }
}

async function switchSession(sessionId) {
    currentSessionId = sessionId;

    // Clear current messages
    const container = document.getElementById('chat-messages');
    container.innerHTML = '';

    // Load history
    try {
        const resp = await fetch(`/chat/history?session_id=${sessionId}`);
        const data = await resp.json();

        for (const msg of data.messages) {
            addMessage(msg.role, msg.content);
        }
    } catch(e) {
        console.error('Failed to load chat history:', e);
    }

    // Update active session in sidebar
    document.querySelectorAll('.session-item').forEach(el => {
        el.classList.remove('active');
    });

    loadSessions();
}

async function deleteSession(sessionId) {
    try {
        const resp = await fetch(`/chat/sessions/${sessionId}`, { method: 'DELETE' });
        if (!resp.ok) {
            console.error('Delete failed:', resp.status, await resp.text());
            return;
        }

        // If we deleted the active session, start a new one
        if (sessionId === currentSessionId) {
            newSession();
        } else {
            loadSessions();
        }
    } catch(e) {
        console.error('Failed to delete session:', e);
    }
}

async function clearAllSessions() {
    if (!confirm('Delete all conversations? This cannot be undone.')) return;

    try {
        const resp = await fetch('/chat/sessions');
        const data = await resp.json();

        for (const s of (data.sessions || [])) {
            await fetch(`/chat/sessions/${s.session_id}`, { method: 'DELETE' });
        }

        newSession();
    } catch(e) {
        console.error('Failed to clear sessions:', e);
    }
}

function newSession() {
    currentSessionId = generateSessionId();

    const container = document.getElementById('chat-messages');
    container.innerHTML = `
        <div class="welcome-message">
            <h2>Hi! I'm your FitMe Coach.</h2>
            <p>Ask me anything about fitness, workouts, or your health data.</p>
            <div class="suggestion-chips">
                <button class="chip" onclick="sendSuggestion(this)">How many steps did I take today?</button>
                <button class="chip" onclick="sendSuggestion(this)">Give me a basketball warmup for home, no equipment</button>
                <button class="chip" onclick="sendSuggestion(this)">Create a weekly running plan for a beginner</button>
                <button class="chip" onclick="sendSuggestion(this)">Analyze my sleep trends</button>
            </div>
        </div>
    `;

    loadSessions();
}

// --- Utilities ---

function handleKeyDown(e) {
    if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        sendMessage(e);
    }
}

function autoResizeTextarea() {
    const textarea = document.getElementById('chat-input');
    textarea.addEventListener('input', function() {
        this.style.height = 'auto';
        this.style.height = Math.min(this.scrollHeight, 150) + 'px';
    });
}

function scrollToBottom() {
    const container = document.getElementById('chat-messages');
    container.scrollTop = container.scrollHeight;
}

function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

function formatMarkdown(text) {
    // Simple markdown rendering
    let html = escapeHtml(text);

    // Code blocks
    html = html.replace(/```(\w*)\n?([\s\S]*?)```/g, '<pre><code>$2</code></pre>');

    // Inline code
    html = html.replace(/`([^`]+)`/g, '<code>$1</code>');

    // Bold
    html = html.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');

    // Italic
    html = html.replace(/\*([^*]+)\*/g, '<em>$1</em>');

    // Headers
    html = html.replace(/^### (.+)$/gm, '<h4>$1</h4>');
    html = html.replace(/^## (.+)$/gm, '<h3>$1</h3>');
    html = html.replace(/^# (.+)$/gm, '<h2>$1</h2>');

    // Unordered lists
    html = html.replace(/^[\-\*] (.+)$/gm, '<li>$1</li>');
    html = html.replace(/(<li>.*<\/li>)/s, '<ul>$1</ul>');

    // Ordered lists
    html = html.replace(/^\d+\. (.+)$/gm, '<li>$1</li>');

    // Line breaks
    html = html.replace(/\n/g, '<br>');

    // Clean up double <br> before/after block elements
    html = html.replace(/<br><(h[234]|ul|ol|pre|li)/g, '<$1');
    html = html.replace(/<\/(h[234]|ul|ol|pre|li)><br>/g, '</$1>');

    return html;
}

function formatDate(isoString) {
    if (!isoString) return 'Unknown';
    const d = new Date(isoString);
    const now = new Date();
    const diff = now - d;

    if (diff < 86400000) { // Less than 1 day
        return 'Today ' + d.toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'});
    } else if (diff < 172800000) { // Less than 2 days
        return 'Yesterday';
    } else {
        return d.toLocaleDateString([], {month: 'short', day: 'numeric'});
    }
}
