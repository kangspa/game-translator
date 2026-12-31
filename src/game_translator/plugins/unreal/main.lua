-- Shows the app's translations in an Unreal game. UE4SS loads this file; Lua there has no sockets, so
-- requests.txt and answers.txt carry the texts: one line each, answers as "source<TAB>translation".
--
-- Everything runs in one loop on the game thread. Other threads corrupt Lua's memory, and hooks on
-- SetText crash some games and miss what C++ code writes, so the loop looks at the widgets instead.

local INTERVAL = 50 -- Milliseconds between two runs.
-- Games with thousands of widgets would stutter without these limits for one run.
local MAX_WIDGETS = 300
local MAX_SECONDS = 0.002
local STABLE_RUNS = 1 -- A text has to stay this long before it is sent...
local TYPED_RUNS = 6 -- ...and longer after it was seen growing letter by letter.
local MAX_LENGTH = 1000 -- In characters, as in the Unity plugin.

-- Unreal starts in the folder of the exe. A full path fails if it has letters outside the code page.
local FOLDER = "ue4ss/Mods/GameTranslator/"
local config = require("config") -- Written by the app at install time.

local requests = assert(io.open(FOLDER .. "requests.txt", "wb"))
local answers = assert(io.open(FOLDER .. "answers.txt", "a+b"))
local answers_read = 0
local unfinished = "" -- The start of a line that the app is still writing.

local translations = {} -- Source -> translation, or false if the original stays.
local own = {} -- Texts that this mod has written.
local shapes = {} -- The same for texts whose numbers are cut out, such as "Score: #".
local requested = {}
local all, text_blocks = {}, 0 -- Every widget with a text: first the TextBlocks, then the RichTextBlocks.
local next_search = 0
local position = 1
local widgets, seen = {}, {} -- Address -> what is known about the widget there, before and in this round.
local waiting = {} -- Widgets that are looked at in every run: {widget, class, state}.
local visible = {} -- Address -> whether the widget there is on the screen in this run.
local fonts = {} -- Address -> true once the font there has the letters of the target language.
local run = 0

local ESCAPES = { ["\\"] = "\\\\", ["\n"] = "\\n", ["\r"] = "\\r", ["\t"] = "\\t" }
local LETTERS = { ["\\"] = "\\", n = "\n", r = "\r", t = "\t" }

local function log(message)
    print("[GameTranslator] " .. message .. "\n")
end

local function send(line)
    requests:write(line, "\n")
    requests:flush()
end

local function unescape(text)
    return (text:gsub("\\(.)", LETTERS))
end

local function cut_numbers(text)
    local numbers = {}
    local shape = text:gsub("%d+", function(number)
        numbers[#numbers + 1] = number
        return "\0"
    end)
    return shape, numbers
end

-- Timers and scores change all the time. With this only the first value is asked for.
local function learn_shape(source, translation)
    local shape, numbers = cut_numbers(source)
    local translated, same = cut_numbers(translation)
    local seen = {}
    for i, number in ipairs(numbers) do
        if seen[number] or same[i] ~= number then
            return -- The translation may have them in another order.
        end
        seen[number] = true
    end
    for _, particle in ipairs({ "을", "를", "은", "는", "이", "가", "과", "와", "으로", "로" }) do
        if translated:find("\0" .. particle, 1, true) then
            return -- Which one is right depends on the number.
        end
    end
    if #numbers > 0 and #numbers == #same then
        shapes[shape] = translated
    end
end

local function translate(text)
    if translations[text] == nil and text:find("%d") then
        local shape, numbers = cut_numbers(text)
        if shapes[shape] then
            local i = 0
            translations[text] = shapes[shape]:gsub("\0", function()
                i = i + 1
                return numbers[i]
            end)
            own[translations[text]] = true
        end
    end
    return translations[text]
end

local function read_answers()
    local size = answers:seek("end")
    if size == answers_read then
        return
    end
    answers:seek("set", answers_read)
    local data = unfinished .. answers:read("a")
    answers_read = size
    local done = 1
    for line, after in data:gmatch("([^\n]*)\n()") do
        done = after
        local source, translation = line:match("^([^\t]*)\t([^\t]*)$")
        if source then
            source, translation = unescape(source), unescape(translation)
            if source ~= translation then
                translations[source] = translation
                own[translation] = true
                learn_shape(source, translation)
            elseif run > 1 then -- What kept its original in an earlier game is asked for again.
                translations[source] = false
            end
        end
    end
    unfinished = data:sub(done)
end

-- Fonts -------------------------------------------------------------------------------------------

local function add_letters(font)
    local fallback = font.CompositeFont.FallbackTypeface.Typeface.Fonts
    if #fallback == 0 then
        -- Used only for letters that the font itself lacks.
        fallback[1] = { Name = FName("Regular"), Font = { FontFilename = config.font, LoadingPolicy = 1 } }
    end
end

local function prepare_fonts()
    local seen = {}
    for _, font in ipairs(FindAllOf("Font") or {}) do
        local address = font:GetAddress()
        if fonts[address] == nil and font:IsValid() and font.FontCacheType == 1 then -- Runtime fonts.
            add_letters(font)
        end
        seen[address] = fonts[address] or false
    end
    fonts = seen
end

local function width(widget, text)
    widget:SetText(FText(text))
    widget:ForceLayoutPrepass()
    return widget:GetDesiredSize().X
end

-- A font with a fallback of its own may still lack the letters. Only measuring a text shows that.
local function check_font(widget, text, state)
    local font = widget.Font.FontObject
    local address = font:IsValid() and font:GetAddress()
    if address and fonts[address] == nil then
        return -- Loaded a moment ago.
    end
    state.font_checked = true
    if not address or fonts[address] then
        return
    end
    fonts[address] = true
    local missing = "\u{F8F1}" -- A code point without a letter.
    if width(widget, config.sample) == width(widget, missing) then
        local fallback = font.CompositeFont.FallbackTypeface.Typeface.Fonts
        for i = 1, #fallback do
            -- Slate keeps pointers to these entries, so they are changed in place.
            fallback[i].Font.FontFaceAsset = nil
            fallback[i].Font.FontFilename = config.font
            fallback[i].Font.LoadingPolicy = 1
        end
    end
    widget:SetText(FText(text))
end

-- Widgets -----------------------------------------------------------------------------------------

local function is_bound(widget, class)
    -- The game computes the text on every frame. SetText would end that and freeze counters.
    return class == "TextBlock" and widget.TextDelegate.FunctionName:ToString() ~= "None"
end

local is_on_screen

local function is_shown(widget)
    if not widget:IsVisible() then
        return false
    end
    local parent = widget:GetParent()
    if not parent:IsValid() then
        if widget:IsA("/Script/UMG.UserWidget") and widget:IsInViewport() then
            return true -- It may still belong to a widget that is hidden by now.
        end
        local tree = widget:GetOuter()
        if not tree:IsValid() or tree:GetClass():GetFName():ToString() ~= "WidgetTree" then
            return true -- A widget that the game has put on the screen itself.
        end
        parent = tree:GetOuter()
    end
    return is_on_screen(parent)
end

function is_on_screen(widget)
    local address = widget:GetAddress()
    if visible[address] == nil then
        visible[address] = is_shown(widget)
    end
    return visible[address]
end

local function request(text, state)
    if run - state.since >= (state.typed and TYPED_RUNS or STABLE_RUNS) then
        requested[text] = true
        send((text:gsub("[\\\n\r\t]", ESCAPES)))
    end
end

local function show(widget, class, text, translation, state)
    if run < state.wait or is_bound(widget, class) then
        return
    end
    -- Some games write their text again on every frame. Fighting that would only flicker.
    state.repeats = state.source == text and run - state.shown < 10 and state.repeats + 1 or 0
    state.source, state.shown = text, run
    if state.repeats > 5 then
        state.wait = run + 200
        return
    end
    widget:SetText(FText(translation))
end

local function can_translate(text)
    -- A single Latin letter is a key, or the start of a sentence that is still being typed.
    return #text > 1 and (utf8.len(text) or #text) <= MAX_LENGTH and text:find("[%a\128-\255]")
end

-- Returns whether the widget waits for something, so it should be looked at again in the next run.
local function look(widget, class, state)
    if state.looked == run then
        return state.waits
    end
    state.looked = run
    local text = widget.Text:ToString()
    if text ~= state.text then
        local grows = state.text ~= "" and #text > #state.text and text:sub(1, #state.text) == state.text
        state.typed = grows or utf8.len(text) == 1
        state.text, state.since = text, run
    end
    if own[text] and class == "TextBlock" and not state.font_checked and is_on_screen(widget) then
        check_font(widget, text, state)
    end
    if own[text] or not can_translate(text) then
        return false
    end
    local translation = translate(text)
    if translation then
        show(widget, class, text, translation, state)
    end
    -- Hidden texts are asked for when they appear.
    if translation ~= nil or not is_on_screen(widget) then
        return false
    end
    if not requested[text] then
        request(text, state)
    end
    return true
end

local function look_at_waiting()
    local still = {}
    for _, each in ipairs(waiting) do
        local widget, class, state = table.unpack(each)
        state.waits = widget:IsValid() and look(widget, class, state)
        if state.waits then
            still[#still + 1] = each
        end
    end
    waiting = still
end

local function find_widgets()
    local start = os.clock()
    prepare_fonts()
    all = FindAllOf("TextBlock") or {} -- With everything derived from it.
    text_blocks = #all
    for _, widget in ipairs(FindAllOf("RichTextBlock") or {}) do
        all[#all + 1] = widget
    end
    local finish = os.clock()
    next_search = finish + (finish - start) * 100
end

local function look_at_widgets()
    if position > #all then -- A new round.
        widgets, seen, position = seen, {}, 1
        if os.clock() >= next_search then
            find_widgets()
        end
    end
    local finish = os.clock() + MAX_SECONDS
    local last = math.min(position + MAX_WIDGETS - 1, #all)
    while position <= last and os.clock() < finish do
        local widget = all[position]
        local class = position <= text_blocks and "TextBlock" or "RichTextBlock"
        position = position + 1 -- Before anything can fail, so the next run goes on after it.
        if widget:IsValid() then
            local address = widget:GetAddress()
            local state = widgets[address]
                or { text = "", since = run, typed = false, shown = -100, repeats = 0, wait = 0 }
            seen[address] = state
            local waited = state.waits
            state.waits = look(widget, class, state)
            if state.waits and not waited then
                waiting[#waiting + 1] = { widget, class, state }
            end
        end
    end
end

-- In some games the developers changed the order of the engine's functions. Calls end up somewhere
-- else there, so one harmless call shows whether the rest may run.
local function calls_work()
    local library = StaticFindObject("/Script/Engine.Default__KismetStringLibrary")
    return library:IsValid() and library:Len("abc") == 3
end

local failures = 0
local loop
loop = LoopInGameThreadWithDelay(INTERVAL, function()
    if run == 0 then
        local ok, works = pcall(calls_work)
        -- Tells the app how it went. No text starts with a tab.
        send(ok and works and "\tready" or "\tunsupported")
        if not (ok and works) then
            CancelDelayedAction(loop)
            return
        end
    end
    run = run + 1
    visible = {}
    local ok, problem = pcall(function()
        read_answers()
        look_at_waiting()
        look_at_widgets()
    end)
    if not ok and failures < 20 then
        failures = failures + 1
        log("failed: " .. tostring(problem))
    end
end)
