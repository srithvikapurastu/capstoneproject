// ==========================================================================
// AI Life Planner — Frontend Controller Application
// ==========================================================================

// Global State
let userToken = localStorage.getItem('user_token') || null;
let currentUser = null;
let activePlanDate = getTodayDateString();
let selectedMoodScore = 0;
let currentTempPlan = null; // Stores AI generated plan before saving
let activeInterruptId = null;
let activeTextChunkEl = null; // Streaming text chunk element

// Charts References
let dailyProgressChart = null;
let moodTrendChart = null;

// Initialization
document.addEventListener('DOMContentLoaded', () => {
    initApp();
});

function getTodayDateString() {
    return new Date().toISOString().split('T')[0];
}

// --- App Shell & Routing ---
async function initApp() {
    document.getElementById('current-date-str').innerText = formatDateHuman(new Date());
    document.getElementById('planner-date').value = getTodayDateString();
    
    // Auth Form Handlers
    document.getElementById('form-login').addEventListener('submit', handleLogin);
    document.getElementById('form-signup').addEventListener('submit', handleSignup);
    document.getElementById('form-profile').addEventListener('submit', handleProfileUpdate);
    document.getElementById('form-plan-generation').addEventListener('submit', handlePlanGeneration);
    document.getElementById('form-mood-log').addEventListener('submit', handleMoodSubmit);

    if (userToken) {
        const ok = await fetchUserProfile();
        if (ok) {
            showAppShell();
        } else {
            showAuthPortal();
        }
    } else {
        showAuthPortal();
    }
}

function showAppShell() {
    document.getElementById('auth-portal').classList.add('hidden');
    document.getElementById('app-shell').classList.remove('hidden');
    document.getElementById('user-display-name').innerText = currentUser.name;
    switchTab('dashboard');
}

function showAuthPortal() {
    document.getElementById('app-shell').classList.add('hidden');
    document.getElementById('auth-portal').classList.remove('hidden');
    toggleAuthBox('login');
}

function toggleAuthBox(mode) {
    if (mode === 'login') {
        document.getElementById('auth-login-box').classList.remove('hidden');
        document.getElementById('auth-signup-box').classList.add('hidden');
    } else {
        document.getElementById('auth-login-box').classList.add('hidden');
        document.getElementById('auth-signup-box').classList.remove('hidden');
    }
}

function switchTab(tabId) {
    // Nav active link styling
    const navItems = document.querySelectorAll('.nav-item');
    navItems.forEach(item => item.classList.remove('active'));
    const activeLink = document.querySelector(`.nav-item[href="#${tabId}"]`);
    if (activeLink) activeLink.classList.add('active');

    // Show active tab view
    const tabViews = document.querySelectorAll('.tab-view');
    tabViews.forEach(view => view.classList.remove('active'));
    document.getElementById(`view-${tabId}`).classList.add('active');

    // Title update
    document.getElementById('view-title').innerText = tabId.charAt(0).toUpperCase() + tabId.slice(1).replace('-', ' ');

    // View specific actions
    if (tabId === 'dashboard') {
        loadDashboardData();
    } else if (tabId === 'today') {
        loadActivePlanData();
    } else if (tabId === 'progress') {
        loadProgressData();
    } else if (tabId === 'profile') {
        populateProfileForm();
    }
}

// --- Fetch User Details ---
async function fetchUserProfile() {
    try {
        const response = await fetch('/api/auth/me', {
            headers: { 'Authorization': `Bearer ${userToken}` }
        });
        if (response.ok) {
            currentUser = await response.json();
            return true;
        }
        return false;
    } catch (e) {
        console.error("Profile fetch error:", e);
        return false;
    }
}

// --- Authentication Submits ---
async function handleLogin(e) {
    e.preventDefault();
    const email = document.getElementById('login-email').value;
    const password = document.getElementById('login-password').value;

    try {
        const response = await fetch('/api/auth/login', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ email, password })
        });
        
        if (response.ok) {
            const data = await response.json();
            userToken = data.token;
            localStorage.setItem('user_token', userToken);
            currentUser = data.user;
            showToast("Successfully logged in", "success");
            showAppShell();
        } else {
            const err = await response.json();
            showToast(err.detail || "Authentication failed", "error");
        }
    } catch (err) {
        showToast("Server connection error", "error");
    }
}

async function handleSignup(e) {
    e.preventDefault();
    const name = document.getElementById('signup-name').value;
    const email = document.getElementById('signup-email').value;
    const password = document.getElementById('signup-password').value;

    try {
        const response = await fetch('/api/auth/register', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name, email, password })
        });
        
        if (response.ok) {
            const data = await response.json();
            userToken = data.token;
            localStorage.setItem('user_token', userToken);
            currentUser = data.user;
            showToast("Account created successfully", "success");
            showAppShell();
        } else {
            const err = await response.json();
            showToast(err.detail || "Registration failed", "error");
        }
    } catch (err) {
        showToast("Server connection error", "error");
    }
}

async function handleLogout() {
    try {
        await fetch('/api/auth/logout', {
            method: 'POST',
            headers: { 'Authorization': `Bearer ${userToken}` }
        });
    } catch (e) {}
    userToken = null;
    currentUser = null;
    localStorage.removeItem('user_token');
    showAuthPortal();
    showToast("Logged out successfully", "info");
}

// --- Profile Update ---
function populateProfileForm() {
    if (!currentUser) return;
    document.getElementById('profile-name').value = currentUser.name || '';
    document.getElementById('profile-workout').value = currentUser.preferred_workout || 'strength_training';
    document.getElementById('profile-fitness').value = currentUser.fitness_goal || 'maintenance';
    document.getElementById('profile-diet').value = currentUser.dietary_preference || 'balanced';
    document.getElementById('profile-wake').value = currentUser.wake_time || '06:30';
    document.getElementById('profile-sleep').value = currentUser.sleep_time || '22:30';
}

async function handleProfileUpdate(e) {
    e.preventDefault();
    const payload = {
        name: document.getElementById('profile-name').value,
        preferred_workout: document.getElementById('profile-workout').value,
        fitness_goal: document.getElementById('profile-fitness').value,
        dietary_preference: document.getElementById('profile-diet').value,
        wake_time: document.getElementById('profile-wake').value,
        sleep_time: document.getElementById('profile-sleep').value
    };

    try {
        const response = await fetch('/api/profile', {
            method: 'PUT',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${userToken}`
            },
            body: JSON.stringify(payload)
        });
        if (response.ok) {
            showToast("Preferences updated & synced with AI Sub-agents", "success");
            await fetchUserProfile(); // refresh local model
        } else {
            showToast("Failed to update profile", "error");
        }
    } catch (e) {
        showToast("Connection failed", "error");
    }
}

// --- Dashboard View Data Loader ---
async function loadDashboardData() {
    document.getElementById('dash-fitness-goal').innerText = formatFitnessGoal(currentUser.fitness_goal);
    
    // Fetch stats
    try {
        const statRes = await fetch('/api/progress/stats', {
            headers: { 'Authorization': `Bearer ${userToken}` }
        });
        if (statRes.ok) {
            const stats = await statRes.json();
            const todayStr = getTodayDateString();
            const todayStats = stats.daily.find(d => d.date === todayStr);
            if (todayStats && todayStats.total_tasks > 0) {
                const completed = todayStats.completed_tasks;
                const total = todayStats.total_tasks;
                const pct = Math.round((completed / total) * 100);
                document.getElementById('dash-tasks-completion').innerText = `${completed}/${total}`;
                document.getElementById('dash-completion-percentage').innerText = `${pct}%`;
            } else {
                document.getElementById('dash-tasks-completion').innerText = '0/0';
                document.getElementById('dash-completion-percentage').innerText = '0%';
            }
        }
    } catch (e) {
        console.error("Dashboard stats failed", e);
    }

    // Load schedule snapshot
    try {
        const planRes = await fetch(`/api/planner/plan/${getTodayDateString()}`, {
            headers: { 'Authorization': `Bearer ${userToken}` }
        });
        const listDiv = document.getElementById('dash-schedule-list');
        const wellnessDiv = document.getElementById('dash-wellness-details');
        
        if (planRes.ok) {
            const plan = await planRes.json();
            
            // Build schedule snapshot
            if (plan.schedule && plan.schedule.length > 0) {
                listDiv.innerHTML = plan.schedule.slice(0, 5).map(item => `
                    <div class="timeline-compact-item">
                        <span class="timeline-time">${item.time_slot}</span>
                        <span class="task-title" style="flex:1; margin-left: 10px;">${item.activity}</span>
                        ${item.completed ? '<i class="fa-solid fa-circle-check text-success" style="color:var(--color-success)"></i>' : '<i class="fa-regular fa-circle text-muted" style="opacity:0.4"></i>'}
                    </div>
                `).join('');
            } else {
                renderDashboardPlanEmpty();
            }

            // Build wellness snapshot
            if (plan.wellness_workout || (plan.wellness_meals && plan.wellness_meals.length > 0)) {
                wellnessDiv.innerHTML = `
                    <div class="wellness-view-box">
                        <div class="wellness-section-card">
                            <h4><i class="fa-solid fa-dumbbell"></i> Daily Workout</h4>
                            <p class="task-title" style="font-size:14px; margin-top:4px;">${plan.wellness_workout || 'Rest Day'}</p>
                        </div>
                        <div class="wellness-section-card">
                            <h4><i class="fa-solid fa-utensils"></i> Meal Plan</h4>
                            <ul class="meal-list" style="margin-top:6px;">
                                ${(plan.wellness_meals || []).map(m => `<li><i class="fa-solid fa-circle"></i> ${m}</li>`).join('')}
                            </ul>
                        </div>
                    </div>
                `;
            }
        } else {
            renderDashboardPlanEmpty();
            wellnessDiv.innerHTML = `
                <div class="empty-state">
                    <i class="fa-solid fa-utensils"></i>
                    <p>Plan meals & exercises with AI.</p>
                </div>
            `;
        }
    } catch (e) {
        renderDashboardPlanEmpty();
    }
}

function renderDashboardPlanEmpty() {
    document.getElementById('dash-schedule-list').innerHTML = `
        <div class="empty-state">
            <i class="fa-solid fa-calendar-xmark"></i>
            <p>No plan active for today yet.</p>
            <button class="btn-primary" onclick="switchTab('planner')">Create Plan</button>
        </div>
    `;
}

// --- AI Planner Workflow Execution ---
async function handlePlanGeneration(e) {
    e.preventDefault();
    const prompt = document.getElementById('planner-prompt').value;
    const targetDate = document.getElementById('planner-date').value;

    const consoleDiv = document.getElementById('console-stream');
    const statusBadge = document.getElementById('planner-status');
    const btnSubmit = document.getElementById('btn-generate-plan');

    // Reset console & streaming state
    consoleDiv.innerHTML = '';
    statusBadge.innerText = 'RUNNING';
    statusBadge.className = 'status-badge running';
    btnSubmit.disabled = true;
    currentTempPlan = null;
    activeTextChunkEl = null;

    appendConsoleLog('node_start', '🔒 Security Checkpoint → Validating request...');

    try {
        const response = await fetch('/api/planner/generate', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${userToken}`
            },
            body: JSON.stringify({ prompt, date: targetDate })
        });

        if (!response.ok) {
            const errData = await response.json().catch(() => ({}));
            throw new Error(errData.detail || `Server error ${response.status}`);
        }

        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';

        while (true) {
            const { value, done } = await reader.read();
            if (done) break;

            buffer += decoder.decode(value, { stream: true });
            // Split on SSE double-newline frame boundaries
            const frames = buffer.split('\n\n');
            buffer = frames.pop(); // keep last (possibly incomplete) frame

            for (const frame of frames) {
                if (!frame.trim()) continue;
                // ADK may send multi-line frames: "event: type\ndata: {...}"
                // We only care about the data line
                const dataLine = frame.split('\n').find(l => l.startsWith('data: '));
                if (!dataLine) continue;
                const rawJson = dataLine.slice(6).trim();
                if (!rawJson) continue;
                try {
                    const event = JSON.parse(rawJson);
                    processAgentEvent(event);
                } catch (e) {
                    console.warn('SSE parse error:', e.message, rawJson.substring(0, 80));
                }
            }
        }

        // Stream ended — finalise status
        if (statusBadge.innerText === 'RUNNING') {
            if (currentTempPlan) {
                statusBadge.innerText = 'COMPLETE';
                statusBadge.className = 'status-badge complete';
                renderTempPlanResult();
            } else {
                statusBadge.innerText = 'ERROR';
                statusBadge.className = 'status-badge error';
                appendConsoleLog('SYSTEM', '⚠ No structured plan was returned by the workflow.');
            }
        }
    } catch (err) {
        statusBadge.innerText = 'ERROR';
        statusBadge.className = 'status-badge error';
        appendConsoleLog('SYSTEM', `Workflow error: ${err.message}`);
        showToast('Daily plan generation failed', 'error');
    } finally {
        btnSubmit.disabled = false;
        activeTextChunkEl = null;
    }
}

function processAgentEvent(event) {
    const consoleDiv = document.getElementById('console-stream');

    // Handle ADK native error events: {errorCode, errorMessage}
    // e.g. 429 Too Many Requests, 503 Unavailable
    if (event.errorCode || event.errorMessage) {
        const errMsg = event.errorMessage || 'AI Planner encountered an error.';
        document.getElementById('planner-status').innerText = 'ERROR';
        document.getElementById('planner-status').className = 'status-badge error';
        let friendlyMsg = errMsg;
        if (errMsg.includes('429') || errMsg.includes('RESOURCE_EXHAUSTED')) {
            friendlyMsg = '⚡ API rate limit reached. Please wait a moment and try again.';
        } else if (errMsg.includes('503') || errMsg.includes('UNAVAILABLE')) {
            friendlyMsg = '🔧 The AI model is currently overloaded. Please try again in a few seconds.';
        }
        appendConsoleLog('node_end', `AI Error: ${friendlyMsg.slice(0, 200)}`);
        return;
    }

    // Check for connection failures injected by our proxy
    if (event.error) {
        document.getElementById('planner-status').innerText = 'BLOCKED';
        document.getElementById('planner-status').className = 'status-badge error';
        consoleDiv.innerHTML += `
            <div class="security-alert-box">
                <i class="fa-solid fa-shield-halved"></i>
                <div>
                    <h4>Security Guard Filter Violation</h4>
                    <p>${event.error}</p>
                </div>
            </div>
        `;
        return;
    }

    // ── ADK event structure detection ─────────────────────────────────────────
    // ADK SSE events have: author, content, partial, turn_complete, actions
    // The final plan lives in event.content as the last model event, or in
    // a serialized Event output that contains the LifePlan dict.

    // 1. Interrupt / HITL pause detection
    //    ADK sends RequestInput as a special event type
    const interruptId = event.interrupt_id 
        || event?.request_input?.interrupt_id
        || event?.actions?.interrupt?.interrupt_id;
    const interruptMsg = event?.message 
        || event?.request_input?.message
        || event?.actions?.interrupt?.message;

    if (interruptId) {
        activeInterruptId = interruptId;
        document.getElementById('approval-message').innerText =
            interruptMsg || 'A plan contains major changes. Please review and confirm.';
        document.getElementById('approval-overlay').classList.remove('hidden');
        appendConsoleLog('SYSTEM', '--> WORKFLOW PAUSED: Awaiting human approval...');
        activeTextChunkEl = null;
        return;
    }

    // 2. Security event — model text starting with ⚠️
    if (event.content && event.content.parts) {
        const fullText = event.content.parts.map(p => p.text || '').join('');
        if (fullText.startsWith('⚠️') || fullText.includes('Security Alert')) {
            document.getElementById('planner-status').innerText = 'BLOCKED';
            document.getElementById('planner-status').className = 'status-badge error';
            consoleDiv.innerHTML += `
                <div class="security-alert-box">
                    <i class="fa-solid fa-shield-halved"></i>
                    <div>
                        <h4>Security Guard Filter Violation</h4>
                        <p>${fullText.replace('⚠️', '').replace(/\*\*/g, '').trim()}</p>
                    </div>
                </div>
            `;
            activeTextChunkEl = null;
            return;
        }
    }

    // 3. Final plan output — look for a JSON blob with plan_summary + schedule + tasks
    const output = event.output || event.result;
    if (output && typeof output === 'object') {
        if (output.plan_summary && output.schedule && output.tasks) {
            currentTempPlan = output;
        }
    }
    // Also try parsing stringified JSON output
    if (output && typeof output === 'string') {
        try {
            const parsed = JSON.parse(output);
            if (parsed.plan_summary && parsed.schedule && parsed.tasks) {
                currentTempPlan = parsed;
            }
        } catch (e) { /* not JSON */ }
    }

    // 4. Agent author label for console
    const author = event.author || (event.node_info && event.node_info.name);
    if (author && !event.partial) {
        const knownAgents = {
            'orchestrator': '🎯 Orchestrator',
            'wellness_agent': '🏃 Wellness Agent',
            'task_routine_agent': '📋 Task Agent',
            'security_checkpoint': '🔒 Security Check',
            'human_approval_gate': '✋ Approval Gate',
            'final_output': '✅ Final Output',
            'life_planner_workflow': '🗓️ Life Planner'
        };
        const label = knownAgents[author] || `[${author}]`;
        // Reset streaming buffer between agents
        activeTextChunkEl = null;
        appendConsoleLog('node_start', `${label} is processing...`);
    }

    // 5. Streaming text chunks
    if (event.content && event.content.parts) {
        const text = event.content.parts.map(p => p.text || '').join('');
        if (text && event.partial !== false) {
            appendTextChunk(text);
        } else if (text && !event.partial) {
            // Complete, non-partial model response
            activeTextChunkEl = null;
            if (text.trim()) {
                const logEl = document.createElement('div');
                logEl.className = 'log-chunk model';
                logEl.innerText = text;
                consoleDiv.appendChild(logEl);
                consoleDiv.scrollTop = consoleDiv.scrollHeight;
            }
        }
    }

    // 6. Turn complete
    if (event.turn_complete === true) {
        activeTextChunkEl = null;
        appendConsoleLog('node_end', '✔ Turn complete');
    }
}

function appendConsoleLog(type, message) {
    const consoleDiv = document.getElementById('console-stream');
    const logEl = document.createElement('div');
    logEl.className = `log-chunk ${type.toLowerCase()}`;
    logEl.innerText = message;
    consoleDiv.appendChild(logEl);
    consoleDiv.scrollTop = consoleDiv.scrollHeight;
}


function appendTextChunk(text) {
    const consoleDiv = document.getElementById('console-stream');
    if (!activeTextChunkEl) {
        activeTextChunkEl = document.createElement('div');
        activeTextChunkEl.className = 'log-chunk model';
        consoleDiv.appendChild(activeTextChunkEl);
    }
    activeTextChunkEl.innerText += text;
    consoleDiv.scrollTop = consoleDiv.scrollHeight;
}

// Resuming HITL Approval workflow
async function submitApproval(action) {
    const overlay = document.getElementById('approval-overlay');
    const statusBadge = document.getElementById('planner-status');
    const targetDate = document.getElementById('planner-date').value;

    let resumeText = 'approve';
    if (action === 'adjust') {
        const textVal = document.getElementById('adjustment-text').value;
        if (!textVal.trim()) {
            showToast("Please describe the adjustments required", "error");
            return;
        }
        resumeText = textVal;
    }

    overlay.classList.add('hidden');
    document.getElementById('adjustment-input-box').classList.add('hidden');
    document.getElementById('adjustment-text').value = '';

    appendConsoleLog("SYSTEM", `Resuming agent with input: "${resumeText}"`);
    statusBadge.innerText = 'RUNNING';
    statusBadge.className = 'status-badge running';
    
    // Disable generation buttons
    document.getElementById('btn-generate-plan').disabled = true;
    currentTempPlan = null;
    activeTextChunkEl = null;

    // Send post request to resume planner
    try {
        const response = await fetch('/api/planner/generate', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${userToken}`
            },
            body: JSON.stringify({
                prompt: resumeText,
                date: targetDate,
                resume_input: resumeText,
                interrupt_id: activeInterruptId
            })
        });

        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';

        while (true) {
            const { value, done } = await reader.read();
            if (done) break;

            buffer += decoder.decode(value, { stream: true });
            const frames = buffer.split('\n\n');
            buffer = frames.pop();

            for (const frame of frames) {
                if (!frame.trim()) continue;
                const dataLine = frame.split('\n').find(l => l.startsWith('data: '));
                if (!dataLine) continue;
                const rawJson = dataLine.slice(6).trim();
                if (!rawJson) continue;
                try {
                    const event = JSON.parse(rawJson);
                    processAgentEvent(event);
                } catch (e) {
                    console.warn('SSE parse error (resume):', e.message);
                }
            }
        }

        if (statusBadge.innerText === 'RUNNING') {
            if (currentTempPlan) {
                statusBadge.innerText = 'COMPLETE';
                statusBadge.className = 'status-badge complete';
                renderTempPlanResult();
            } else {
                statusBadge.innerText = 'ERROR';
                statusBadge.className = 'status-badge error';
                appendConsoleLog('SYSTEM', '⚠ No plan returned after resume.');
            }
        }
    } catch (e) {
        statusBadge.innerText = 'ERROR';
        statusBadge.className = 'status-badge error';
        appendConsoleLog('SYSTEM', `Resume error: ${e.message}`);
    } finally {
        document.getElementById('btn-generate-plan').disabled = false;
        activeTextChunkEl = null;
    }
}

function showAdjustmentForm() {
    document.getElementById('adjustment-input-box').classList.remove('hidden');
}

function hideAdjustmentForm() {
    document.getElementById('adjustment-input-box').classList.add('hidden');
}

// Render generated plan in console to allow user to save it
function renderTempPlanResult() {
    const consoleDiv = document.getElementById('console-stream');
    const container = document.createElement('div');
    container.className = 'card planner-result-card';
    container.style = 'margin-top:20px; border-color:var(--color-success); background:rgba(16,185,129,0.04);';

    const plan = currentTempPlan;
    const wellness = plan.wellness || {};
    const schedCount = (plan.schedule || []).length;
    const taskCount  = (plan.tasks || []).length;
    const meals      = wellness.meals || [];

    container.innerHTML = `
        <h4 style="color:var(--color-success); font-size:16px; margin-bottom:8px;">
            <i class="fa-solid fa-circle-check"></i> Daily Plan Ready!
        </h4>
        <p style="font-size:13.5px; color:var(--text-muted); margin-bottom:14px;">${plan.plan_summary || ''}</p>
        <div style="display:grid; grid-template-columns:repeat(3,1fr); gap:10px; margin-bottom:16px;">
            <div style="background:rgba(255,255,255,0.04); border:1px solid var(--border-subtle); border-radius:8px; padding:12px; text-align:center;">
                <div style="font-size:20px; font-weight:800; color:var(--color-secondary);">${schedCount}</div>
                <div style="font-size:10px; color:var(--text-muted); margin-top:4px; letter-spacing:.5px;">SCHEDULE BLOCKS</div>
            </div>
            <div style="background:rgba(255,255,255,0.04); border:1px solid var(--border-subtle); border-radius:8px; padding:12px; text-align:center;">
                <div style="font-size:20px; font-weight:800; color:var(--color-warning);">${taskCount}</div>
                <div style="font-size:10px; color:var(--text-muted); margin-top:4px; letter-spacing:.5px;">PRIORITY TASKS</div>
            </div>
            <div style="background:rgba(255,255,255,0.04); border:1px solid var(--border-subtle); border-radius:8px; padding:12px; text-align:center;">
                <div style="font-size:20px; font-weight:800; color:var(--color-success);">${meals.length || 0}</div>
                <div style="font-size:10px; color:var(--text-muted); margin-top:4px; letter-spacing:.5px;">MEAL ITEMS</div>
            </div>
        </div>
        ${wellness.workout ? `<p style="font-size:12.5px; color:var(--text-muted); margin-bottom:14px;"><i class="fa-solid fa-dumbbell" style="color:var(--color-secondary);"></i> Workout: <strong>${wellness.workout}</strong></p>` : ''}
        <button onclick="approveAndSaveTempPlan()" class="btn-primary" style="background:var(--color-success); border-color:var(--color-success); width:100%;">
            <i class="fa-solid fa-save"></i> Save Plan to My Schedule
        </button>
    `;
    consoleDiv.appendChild(container);
    consoleDiv.scrollTop = consoleDiv.scrollHeight;
}

async function approveAndSaveTempPlan() {
    if (!currentTempPlan) return;
    const targetDate = document.getElementById('planner-date').value;
    
    const wellness = currentTempPlan.wellness || {};
    const payload = {
        date: targetDate,
        plan_summary: currentTempPlan.plan_summary || '',
        wellness_workout: wellness.workout || '',
        wellness_meals: wellness.meals || [],
        wellness_hydration: wellness.hydration_goals || wellness.hydration || '2-3 L',
        schedule: currentTempPlan.schedule || [],
        tasks: currentTempPlan.tasks || []
    };

    try {
        const response = await fetch('/api/planner/approve', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${userToken}`
            },
            body: JSON.stringify(payload)
        });
        if (response.ok) {
            showToast("Plan saved successfully", "success");
            activePlanDate = targetDate;
            switchTab('today');
        } else {
            showToast("Failed to save plan", "error");
        }
    } catch (e) {
        showToast("Connection error", "error");
    }
}

// --- Today's Plan View Loader ---
function shiftDate(offset) {
    // Use noon local time to avoid UTC midnight boundary shifts across timezones
    const d = new Date(activePlanDate + 'T12:00:00');
    d.setDate(d.getDate() + offset);
    activePlanDate = d.toISOString().split('T')[0];
    loadActivePlanData();
}

async function loadActivePlanData() {
    // Use noon local time to avoid UTC date shifting in IST/other UTC+x timezones
    const displayDate = new Date(activePlanDate + 'T12:00:00');
    document.getElementById('active-plan-date').innerText = formatDateHuman(displayDate);
    const container = document.getElementById('plan-display-container');

    try {
        const response = await fetch(`/api/planner/plan/${activePlanDate}`, {
            headers: { 'Authorization': `Bearer ${userToken}` }
        });

        if (response.ok) {
            const plan = await response.json();
            renderActivePlan(plan);
        } else {
            container.innerHTML = `
                <div class="empty-state">
                    <i class="fa-solid fa-folder-open"></i>
                    <p>No active plan found for this date.</p>
                    <button onclick="switchTab('planner')" class="btn-primary">Generate Daily Plan</button>
                </div>
            `;
        }
    } catch (e) {
        showToast("Failed to load plan", "error");
    }
}

function renderActivePlan(plan) {
    const container = document.getElementById('plan-display-container');

    const scheduleHtml = plan.schedule.map(item => `
        <div class="timeline-item ${item.completed ? 'completed' : ''}" id="sched-item-${item.id}">
            <div class="timeline-bullet"></div>
            <span class="timeline-time">${item.time_slot}</span>
            <div class="timeline-card">
                <div class="timeline-card-content">
                    <h4>${item.activity}</h4>
                    ${item.notes ? `<p>${item.notes}</p>` : ''}
                </div>
                <label class="checkbox-container">
                    <input type="checkbox" ${item.completed ? 'checked' : ''} onchange="toggleScheduleItem(${item.id}, this.checked)">
                    <span class="checkmark"></span>
                </label>
            </div>
        </div>
    `).join('');

    const tasksHtml = plan.tasks.map(task => `
        <div class="checklist-item ${task.completed ? 'completed' : ''}" id="task-item-${task.id}">
            <div class="checklist-left">
                <label class="checkbox-container">
                    <input type="checkbox" ${task.completed ? 'checked' : ''} onchange="toggleTaskItem(${task.id}, this.checked)">
                    <span class="checkmark"></span>
                </label>
                <div>
                    <span class="task-title">${task.task}</span>
                    <div class="task-meta" style="margin-top: 4px;">
                        <span class="badge-priority ${task.priority.toLowerCase()}">${task.priority}</span>
                        ${task.deadline ? `<span style="font-size:12px; color:var(--text-muted)"><i class="fa-regular fa-clock"></i> ${task.deadline}</span>` : ''}
                    </div>
                </div>
            </div>
        </div>
    `).join('');

    const mealsHtml = (plan.wellness_meals || []).map(m => `
        <li><i class="fa-solid fa-circle"></i> ${m}</li>
    `).join('');

    container.innerHTML = `
        <p style="font-size:15px; line-height:1.6; margin-bottom: 28px; padding-bottom: 16px; border-bottom:1px solid var(--border-subtle)">
            <strong>Summary:</strong> ${plan.plan_summary}
        </p>
        
        <div class="plan-layout-grid">
            <!-- Timeline (Schedule) -->
            <div>
                <h3 style="font-size:18px; margin-bottom: 20px;"><i class="fa-solid fa-list-timeline"></i> Timeline Schedule</h3>
                <div class="timeline-list">
                    ${scheduleHtml}
                </div>
            </div>

            <!-- Sidebar Checklist & Wellness -->
            <div style="display:flex; flex-direction:column; gap:28px;">
                <div class="card glass">
                    <h3 style="font-size:16px; margin-bottom: 16px;"><i class="fa-solid fa-clipboard-list"></i> Daily Tasks</h3>
                    <div class="task-checklist">
                        ${tasksHtml || '<p class="subtitle" style="margin:0;">No tasks defined for today.</p>'}
                    </div>
                </div>

                <div class="card glass">
                    <h3 style="font-size:16px; margin-bottom: 16px;"><i class="fa-solid fa-heart-pulse"></i> Wellness Habit</h3>
                    <div class="wellness-view-box">
                        <div class="wellness-section-card">
                            <h4><i class="fa-solid fa-dumbbell"></i> Workout Split</h4>
                            <p class="task-title" style="font-size:13.5px; margin-top:4px;">${plan.wellness_workout || 'Rest Day'}</p>
                        </div>
                        <div class="wellness-section-card">
                            <h4><i class="fa-solid fa-utensils"></i> Meal Recipes</h4>
                            <ul class="meal-list" style="margin-top:6px;">
                                ${mealsHtml || '<li>No meal plan generated</li>'}
                            </ul>
                        </div>
                        <div class="wellness-section-card">
                            <h4><i class="fa-solid fa-glass-water"></i> Hydration Target</h4>
                            <p class="task-title" style="font-size:13px; margin-top:4px; color:var(--text-muted)">${plan.wellness_hydration || '2-3 L'}</p>
                        </div>
                    </div>
                </div>
            </div>
        </div>
    `;
}

// Checkbox interactive handlers
async function toggleTaskItem(taskId, checked) {
    const itemEl = document.getElementById(`task-item-${taskId}`);
    if (checked) itemEl.classList.add('completed');
    else itemEl.classList.remove('completed');

    try {
        await fetch(`/api/planner/tasks/${taskId}/toggle_raw`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${userToken}`
            },
            body: JSON.stringify({ completed: checked })
        });
    } catch (e) {
        showToast("Failed to save task completion status", "error");
    }
}

async function toggleScheduleItem(itemId, checked) {
    const itemEl = document.getElementById(`sched-item-${itemId}`);
    if (checked) itemEl.classList.add('completed');
    else itemEl.classList.remove('completed');

    try {
        await fetch(`/api/planner/schedule/${itemId}/toggle_raw`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${userToken}`
            },
            body: JSON.stringify({ completed: checked })
        });
    } catch (e) {
        showToast("Failed to save schedule completion status", "error");
    }
}

// --- Mood Tracker Logging ---
function selectMood(score) {
    selectedMoodScore = score;
    const btns = document.querySelectorAll('.mood-btn');
    btns.forEach(btn => btn.classList.remove('selected'));
    
    const activeBtn = document.querySelector(`.mood-btn[data-score="${score}"]`);
    if (activeBtn) activeBtn.classList.add('selected');
}

async function handleMoodSubmit(e) {
    e.preventDefault();
    if (selectedMoodScore === 0) {
        showToast("Please choose a mood score rating", "error");
        return;
    }
    const note = document.getElementById('mood-note').value;
    const payload = {
        date: getTodayDateString(),
        mood_score: selectedMoodScore,
        note: note
    };

    try {
        const response = await fetch('/api/progress/mood', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${userToken}`
            },
            body: JSON.stringify(payload)
        });
        if (response.ok) {
            showToast("Mood logged successfully", "success");
            document.getElementById('mood-note').value = '';
            // Reset mood buttons
            selectedMoodScore = 0;
            document.querySelectorAll('.mood-btn').forEach(btn => btn.classList.remove('selected'));
            
            // Reload analytics graphs
            loadProgressData();
        } else {
            showToast("Failed to log mood", "error");
        }
    } catch (e) {
        showToast("Connection failed", "error");
    }
}

// --- Progress & Chart.js rendering ---
async function loadProgressData() {
    try {
        const progressRes = await fetch('/api/progress/stats', {
            headers: { 'Authorization': `Bearer ${userToken}` }
        });
        const moodRes = await fetch('/api/progress/moods', {
            headers: { 'Authorization': `Bearer ${userToken}` }
        });

        if (progressRes.ok && moodRes.ok) {
            const stats = await progressRes.json();
            const moods = await moodRes.json();
            
            renderProgressCharts(stats, moods.moods);
        }
    } catch (e) {
        console.error("Progress fetch error", e);
    }
}

function renderProgressCharts(stats, moods) {
    // Compute streak from consecutive mood log days
    let streak = 0;
    if (moods && moods.length > 0) {
        const today = new Date();
        let checkDate = new Date(today);
        checkDate.setHours(0, 0, 0, 0);
        const sortedDates = moods.map(m => m.date).sort().reverse();
        for (let i = 0; i < sortedDates.length; i++) {
            const expected = checkDate.toISOString().split('T')[0];
            if (sortedDates[i] === expected) {
                streak++;
                checkDate.setDate(checkDate.getDate() - 1);
            } else {
                break;
            }
        }
    }
    document.getElementById('analytics-streak').innerText = streak > 0 ? `${streak} day${streak !== 1 ? 's' : ''}` : '0 days';

    // 1. Daily Task Completion Chart
    const dailyLabels = stats.daily.map(d => formatDateLabel(d.date));
    const dailyCompletionRate = stats.daily.map(d => d.total_tasks > 0 ? Math.round((d.completed_tasks / d.total_tasks) * 100) : 0);

    // Average completion
    if (dailyCompletionRate.length > 0) {
        const avg = Math.round(dailyCompletionRate.reduce((a, b) => a + b, 0) / dailyCompletionRate.length);
        document.getElementById('analytics-avg').innerText = `${avg}%`;
    } else {
        document.getElementById('analytics-avg').innerText = '0%';
    }

    if (dailyProgressChart) dailyProgressChart.destroy();
    
    const ctxDaily = document.getElementById('chart-daily-progress').getContext('2d');
    dailyProgressChart = new Chart(ctxDaily, {
        type: 'bar',
        data: {
            labels: dailyLabels.length > 0 ? dailyLabels : ['No Data'],
            datasets: [{
                label: 'Task Completion Rate (%)',
                data: dailyCompletionRate.length > 0 ? dailyCompletionRate : [0],
                backgroundColor: 'rgba(59, 130, 246, 0.4)',
                borderColor: '#3b82f6',
                borderWidth: 2,
                borderRadius: 6,
                barThickness: 28,
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: { display: false }
            },
            scales: {
                y: { min: 0, max: 100, grid: { color: 'rgba(255,255,255,0.05)' }, ticks: { color: '#9ca3af' } },
                x: { grid: { display: false }, ticks: { color: '#9ca3af' } }
            }
        }
    });

    // 2. Mood Trends Chart
    const moodLabels = moods.map(m => formatDateLabel(m.date));
    const moodData = moods.map(m => m.mood_score);

    if (moodTrendChart) moodTrendChart.destroy();

    const ctxMood = document.getElementById('chart-mood').getContext('2d');
    moodTrendChart = new Chart(ctxMood, {
        type: 'line',
        data: {
            labels: moodLabels.length > 0 ? moodLabels : ['No Data'],
            datasets: [{
                label: 'Mood Level',
                data: moodData.length > 0 ? moodData : [0],
                borderColor: '#8b5cf6',
                backgroundColor: 'rgba(139, 92, 246, 0.1)',
                borderWidth: 3,
                tension: 0.4,
                fill: true,
                pointBackgroundColor: '#8b5cf6',
                pointRadius: 4,
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: { display: false }
            },
            scales: {
                y: { min: 0, max: 10, grid: { color: 'rgba(255,255,255,0.05)' }, ticks: { color: '#9ca3af', stepSize: 1 } },
                x: { grid: { display: false }, ticks: { color: '#9ca3af' } }
            }
        }
    });
}

// --- Utils & Toast Helpers ---
function formatDateHuman(dateObj) {
    return dateObj.toLocaleDateString('en-US', {
        weekday: 'short',
        month: 'short',
        day: 'numeric',
        year: 'numeric'
    });
}

function formatDateLabel(dateStr) {
    const parts = dateStr.split('-');
    if (parts.length !== 3) return dateStr;
    return `${parts[1]}/${parts[2]}`; // MM/DD
}

function formatFitnessGoal(goal) {
    const m = {
        'muscle_gain': 'Build Muscle',
        'weight_loss': 'Fat Loss',
        'maintenance': 'Maintain Fitness',
        'flexibility': 'Recovery Flow'
    };
    return m[goal] || goal;
}

function showToast(message, type = 'info') {
    const container = document.getElementById('toast-container');
    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    
    let icon = 'fa-info-circle';
    if (type === 'success') icon = 'fa-circle-check';
    if (type === 'error') icon = 'fa-circle-exclamation';

    toast.innerHTML = `<i class="fa-solid ${icon}"></i> <span>${message}</span>`;
    container.appendChild(toast);

    setTimeout(() => {
        toast.style.opacity = '0';
        toast.style.transform = 'translateX(120%)';
        setTimeout(() => toast.remove(), 300);
    }, 4000);
}
