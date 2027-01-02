using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Net;
using System.Net.Http;
using System.Text.RegularExpressions;
using System.Threading.Tasks;

namespace GameTranslator;

/// <summary>Where a UI element has a text. Drawn: its own code draws it, and it can draw many.</summary>
internal enum Place
{
    Text,
    Tooltip,
    Drawn,
}

/// <summary>What the translations need from the game's UI. Free of Godot types, so it can be tested alone.</summary>
internal interface IScreen
{
    /// <summary>Whether the player can see a UI element right now, so not if it is scrolled off the screen.</summary>
    bool IsVisible(object target);

    /// <summary>Returns the text a UI element shows now, or null when it is gone. Drawn text cannot be read: "".</summary>
    string? Read(object target, Place place);

    /// <summary>Changes the text of a UI element, or makes it draw its texts again.</summary>
    void Write(object target, Place place, string text);

    /// <summary>Whether the text being shown right now comes from a mod's code.</summary>
    bool CalledByMod();

    void Log(string message);
}

/// <summary>
/// Decides which texts to translate, asks the app for them in the background, and updates the UI when answers arrive.
///
/// A "source" is the text sent to the app. Formatted templates ("Deal 5 damage") never go to the app themselves: they
/// are kept as pieces that remember their source ("Deal {Damage} damage") and are looked up in what the UI shows.
/// </summary>
internal sealed partial class Translations
{
    private const int MaxPieces = 1000;
    private const int RecentPieces = 256;
    private const int MaxWaiting = 1000;
    private const int MaxElements = 1000;
    private const int MaxText = 8000;
    // Longer text without a table entry is a log or a list, not a sentence.
    private const int MaxHardCoded = 1500;
    private const int MinListedNames = 3;

    // An ordinary word, not a part of a path, an identifier, a version or a web address.
    [GeneratedRegex(@"(?<![\w./\\:@])[A-Za-z][a-z]+(?![\w/\\@]|[.:]\S)")]
    private static partial Regex LatinWord();

    private sealed record Piece(string Output, string Source, Func<string, string?> Render);

    private sealed record Shown(
        WeakReference<object> Target, Place Place, string Original, string Text, List<Piece> Pieces);

    private sealed class Request(string source)
    {
        public readonly string Source = source;
        public readonly List<Shown> Shown = [];
        // Asked for one at a time, so that a long text lets others go in between. Answers replace their part.
        public readonly string[] Parts = GameText.Cut(source);
        public int Answered;
        public long Order;
        public int Tries;
        public int Failures;
    }

    private readonly object _gate = new();
    private readonly IScreen _screen;
    // The first and last letter of a script that only the target language uses.
    private readonly (char First, char Last)? _ownScript;
    private readonly Regex _foreignScript;
    private readonly bool _latinIsForeign;
    private readonly HttpClient _http;
    private readonly string _url;

    // null: the app has no translation, so the original stays.
    private readonly Dictionary<string, string?> _answers = [];
    private readonly Dictionary<string, Piece> _pieces = [];
    private readonly Queue<string> _pieceOrder = new();
    private readonly Piece?[] _recent = new Piece?[RecentPieces];
    private int _nextRecent;
    private readonly List<Piece> _lasting = [];
    private readonly List<Piece> _names = [];
    private readonly Dictionary<string, Request> _waiting = [];
    private readonly HashSet<string> _finished = [];
    private readonly ConcurrentQueue<(Request Request, string? Answer, string Problem, long Milliseconds)> _results = new();
    // Texts that mods measure or draw themselves, and what is drawn for them.
    private readonly Dictionary<string, string> _drawn = [];
    private (object Target, Place Place, string Text) _last;
    private long _order;
    private bool _busy;
    private readonly TimeSpan _firstRetry;
    private DateTime _retryAt;
    private TimeSpan _retryDelay;
    private bool? _connected;
    private int _translated;

    public Translations(IScreen screen, string target, int port, TimeSpan? firstRetry = null)
    {
        _screen = screen;
        const string kana = "ぁ-ゖァ-ヺ", han = "㐀-䶿一-鿿", hangul = "가-힣";
        (_ownScript, _foreignScript) = target switch
        {
            "ko" => (('가', '힣'), new Regex($"[{kana}{han}]")),
            "ja" => (('ぁ', 'ヺ'), new Regex($"[{hangul}{han}]")),
            "zh" => (((char, char)?)null, new Regex($"[{hangul}{kana}]")),
            _ => (null, new Regex($"[{hangul}{kana}{han}]")),
        };
        _latinIsForeign = target != "en";
        _firstRetry = firstRetry ?? TimeSpan.FromSeconds(5);
        _retryDelay = _firstRetry;
        _url = $"http://127.0.0.1:{port}/translate?from=auto&to={target}&text=";
        // The app holds requests for up to 130 seconds until the player has picked a game.
        _http = new HttpClient(new SocketsHttpHandler { UseProxy = false }) { Timeout = TimeSpan.FromSeconds(150) };
    }

    /// <summary>Whether text has letters that only the target language uses.</summary>
    public bool HasOwnScript(string text) =>
        _ownScript is { } script && text.AsSpan().ContainsAnyInRange(script.First, script.Last);

    public bool IsInTargetLanguage(string text)
    {
        // Mods also put official names into their own sentences: "获得 가시".
        return HasOwnScript(text) && !_foreignScript.IsMatch(text);
    }

    /// <summary>Whether text has something to translate, if it is known to be real text and not code or a name.</summary>
    public bool IsForeign(string text)
    {
        if (IsInTargetLanguage(text))
        {
            return false;
        }
        string words = GameText.Words(text);
        return _foreignScript.IsMatch(words) || (_latinIsForeign && LatinWord().IsMatch(words));
    }

    /// <summary>Returns the translation of a source, or null while there is none.</summary>
    public string? Find(string source)
    {
        lock (_gate)
        {
            return _answers.GetValueOrDefault(source);
        }
    }

    /// <summary>Stores a translation that needs no request, or null to always show the original.</summary>
    public void Know(string source, string? translation)
    {
        lock (_gate)
        {
            _answers[source] = translation;
        }
    }

    /// <summary>Goes back to the original of a source whose translation cannot be used.</summary>
    public void Reject(string source, string reason)
    {
        lock (_gate)
        {
            _answers[source] = null;
        }
        _screen.Log($"kept the original, {reason}: {Shorten(source)}");
    }

    /// <summary>Keeps a translation that still has foreign words from being sent as a new text.</summary>
    public void MarkTranslated(string output, string source)
    {
        if (!IsInTargetLanguage(output))
        {
            AddPiece(output, source, _ => null);
        }
    }

    /// <summary>Remembers a text of a mod that the game shows as it is, alone or inside other text.</summary>
    public void AddLastingPiece(string text, bool insideOthers)
    {
        var piece = new Piece(text, text, translation => translation);
        lock (_gate)
        {
            _pieces[text] = piece;
            (insideOthers ? _lasting : _names).Add(piece);
        }
    }

    /// <summary>
    /// Remembers that output, which can appear in the UI alone or inside other text, was made from source.
    /// render turns the translated source into the text to show, or returns null if that is not possible any more.
    /// </summary>
    public void AddPiece(string output, string source, Func<string, string?> render)
    {
        if (string.IsNullOrWhiteSpace(output) || output.Length > MaxText)
        {
            return;
        }
        var piece = new Piece(output, source, render);
        lock (_gate)
        {
            bool known = _pieces.ContainsKey(output);
            _pieces[output] = piece;
            int recent = Array.FindIndex(_recent, other => other?.Output == output);
            if (recent >= 0)
            {
                _recent[recent] = piece;
            }
            else
            {
                _recent[_nextRecent] = piece;
                _nextRecent = (_nextRecent + 1) % RecentPieces;
            }
            if (!known)
            {
                _pieceOrder.Enqueue(output);
                if (_pieceOrder.Count > MaxPieces)
                {
                    _pieces.Remove(_pieceOrder.Dequeue());
                }
            }
        }
    }

    /// <summary>Returns what to show for a text that reaches the UI, and asks for missing translations.</summary>
    public string Show(object target, Place place, string text)
    {
        if (string.IsNullOrEmpty(text) || text.Length > MaxText)
        {
            return text;
        }
        lock (_gate)
        {
            // Setters of the game's labels call Godot's setters with the text that was just handled.
            if (!HasLetter(text) || (_last.Target == target && _last.Place == place && _last.Text == text))
            {
                return text;
            }
            List<Piece> pieces = FindPieces(text);
            if (pieces.Count == 0)
            {
                if (HardCoded(text, text) is not { } piece)
                {
                    return text;
                }
                pieces = [piece];
            }
            return Track(target, place, text, pieces);
        }
    }

    /// <summary>Returns what to draw for a text that a UI element draws itself.</summary>
    public string Draw(object target, string text, Func<string, bool> isTooWide)
    {
        lock (_gate)
        {
            if (string.IsNullOrEmpty(text) || Uncut(text, isTooWide) is not { } whole)
            {
                return text;
            }
            string shown = Show(target, Place.Drawn, whole);
            return shown == whole ? text : shown;
        }
    }

    /// <summary>Returns the text to measure for one that may be drawn, so that the translation gets the right place.</summary>
    public string Measure(string text)
    {
        if (string.IsNullOrEmpty(text))
        {
            return text;
        }
        lock (_gate)
        {
            if (_drawn.TryGetValue(text, out string? shown))
            {
                return shown;
            }
            if (!GameText.IsLong(text) && HasLetter(text))
            {
                KeepDrawn(text, text);
            }
            return text;
        }
    }

    /// <summary>Applies answers and sends the next request. Call this on the game's main thread, once per frame.</summary>
    public void Pump()
    {
        while (_results.TryDequeue(out var result))
        {
            _busy = false;
            Finish(result.Request, result.Answer, result.Problem, result.Milliseconds);
        }
        if (_busy || _waiting.Count == 0 || DateTime.UtcNow < _retryAt)
        {
            return;
        }
        Request? next = Next();
        if (next != null)
        {
            _busy = true;
            string part = next.Parts[next.Answered];
            _ = Task.Run(() => Ask(next, part));
        }
    }

    /// <summary>
    /// Returns the whole of a text that a mod measured and then cut to "Some long na...", other texts as they are,
    /// or null if several texts start like that.
    /// </summary>
    private string? Uncut(string text, Func<string, bool> isTooWide)
    {
        string start = text.TrimEnd('.', '…');
        if (!IsCut(text) || !HasLetter(start))
        {
            return text;
        }
        string? whole = null;
        foreach (string other in _drawn.Keys)
        {
            // A mod can also measure ever shorter starts of the whole text.
            if (other.Length <= start.Length || !other.StartsWith(start, StringComparison.Ordinal) || IsCut(other)
                || whole?.StartsWith(other, StringComparison.Ordinal) == true || !isTooWide(other))
            {
                continue;
            }
            if (whole != null && !other.StartsWith(whole, StringComparison.Ordinal))
            {
                return null;
            }
            whole = other;
        }
        return whole ?? text;

        static bool IsCut(string text) => text.EndsWith("...", StringComparison.Ordinal) || text.EndsWith('…');
    }

    private void KeepDrawn(string text, string shown)
    {
        // shortcut: a cut text that a mod does not measure again is then translated as it is.
        if (_drawn.Count > 5000)
        {
            _drawn.Clear();
        }
        _drawn[text] = shown;
    }

    /// <summary>
    /// Returns a piece for text that did not come from the game's tables, or null if it is not for the app.
    /// unknown is the text without the pieces that are translated on their own.
    /// </summary>
    private Piece? HardCoded(string text, string unknown)
    {
        if (IsInTargetLanguage(text) || text.Length > MaxHardCoded || _finished.Contains(text))
        {
            return null;
        }
        string words = GameText.Words(unknown);
        // "▶ Name" and "▼ Name" are one text for the app.
        string label = GameText.WithoutBullet(text);
        string source = GameText.TakeNumbers(label, out List<string> numbers);
        // English on screen can be a name or a code; it counts as text only when a mod's code shows it.
        bool isText = _foreignScript.IsMatch(words)
            || (_latinIsForeign && LatinWord().IsMatch(words)
                && (_answers.ContainsKey(source) || _waiting.ContainsKey(source) || _screen.CalledByMod()));
        return isText ? new Piece(label, source, answer => GameText.PutNumbers(answer, numbers)) : null;
    }

    private List<Piece> FindPieces(string text)
    {
        var found = new List<Piece>();
        if (_pieces.TryGetValue(text, out Piece? whole))
        {
            found.Add(whole);
        }
        AddContained(_recent);
        AddContained(_lasting);
        found.Sort(LongestFirst);
        // The main menu lists the names of all mods in one text, which would take the app many seconds.
        // A name inside a longer known text, such as a description, is a word of that text.
        List<Piece> names = _names.FindAll(name => IndexOf(text, name.Output, 0) >= 0 && IndexOf(
            found.Where(piece => piece.Output.Length > name.Output.Length).Aggregate(text, Hide), name.Output, 0) >= 0);
        if (names.Count >= MinListedNames)
        {
            found.AddRange(names);
        }
        if (found.Count == 0)
        {
            return found;
        }

        // A line with other foreign words is translated as a whole: its pieces matched by chance or are half a sentence.
        found.Sort(LongestFirst);
        string rest = found.Aggregate(text, Hide);
        string[] lines = text.Split('\n');
        var others = new List<Piece>();
        foreach ((int index, string line) in rest.Split('\n').Index())
        {
            bool isForeign = _foreignScript.IsMatch(line);
            if (!isForeign && !(_latinIsForeign && LatinWord().IsMatch(GameText.Words(line))))
            {
                continue;
            }
            Piece? other = HardCoded(lines[index].Trim(), line);
            if (other != null)
            {
                others.Add(other);
            }
            // Other English can be a name or a code, next to which the pieces are still right.
            if (other != null || isForeign)
            {
                lines[index] = "";
            }
        }
        string usable = string.Join('\n', lines);
        found.RemoveAll(piece => IndexOf(usable, piece.Output, 0) < 0);
        if (found.Count > 0)
        {
            found.AddRange(others);
            found.Sort(LongestFirst);
        }
        return found;

        void AddContained(IEnumerable<Piece?> pieces)
        {
            string? bare = text.Contains("[/img]") ? GameText.WithoutImagePaths(text) : null;
            foreach (Piece? piece in pieces)
            {
                if (piece == null || piece == whole)
                {
                    continue;
                }
                if (piece.Output.Length < text.Length && IndexOf(text, piece.Output, 0) >= 0)
                {
                    found.Add(piece);
                }
                else if (bare != null && piece.Output.Contains("[/img]")
                    && IndexOf(bare, GameText.WithoutImagePaths(piece.Output), 0) >= 0
                    && GameText.FindWithOtherImages(text, piece.Output, out Func<string, string> swap) is { } output)
                {
                    found.Add(new Piece(
                        output, piece.Source, answer => piece.Render(answer) is { } shown ? swap(shown) : null));
                }
            }
        }

        static int LongestFirst(Piece a, Piece b) => b.Output.Length.CompareTo(a.Output.Length);

        static string Hide(string text, Piece piece) =>
            Replace(text, piece.Output, Regex.Replace(piece.Output, "[^\n]+", "\0"));
    }

    /// <summary>Returns text with its pieces translated, and waits for those that are not.</summary>
    private string Track(object target, Place place, string text, List<Piece> pieces)
    {
        string shown = text;
        var missing = new List<string>();
        foreach (Piece piece in pieces)
        {
            if (!_answers.TryGetValue(piece.Source, out string? answer))
            {
                missing.Add(piece.Source);
            }
            else if (answer != null && shown.Contains(piece.Output) && piece.Render(answer) is { } translated)
            {
                shown = Replace(shown, piece.Output, translated);
            }
        }
        foreach (string source in missing)
        {
            if (!_waiting.TryGetValue(source, out Request? request))
            {
                _waiting[source] = request = new Request(source);
            }
            request.Order = ++_order;
            request.Shown.RemoveAll(other => !other.Target.TryGetTarget(out object? seen)
                || (seen == target && other.Place == place));
            request.Shown.Add(new Shown(new WeakReference<object>(target), place, text, shown, pieces));
            if (request.Shown.Count > MaxElements)
            {
                request.Shown.RemoveAt(0);
            }
        }
        if (_waiting.Count > MaxWaiting)
        {
            _waiting.Remove(_waiting.Values.MinBy(request => request.Order)!.Source);
        }
        if (shown != text)
        {
            if (_finished.Count > 5000)
            {
                _finished.Clear();
            }
            _finished.Add(shown);
        }
        if (place == Place.Drawn)
        {
            KeepDrawn(text, shown);
        }
        _last = (target, place, shown);
        return shown;
    }

    /// <summary>Picks the shortest text on the screen, or else the newest one, with long ones last.</summary>
    private Request? Next()
    {
        lock (_gate)
        {
            Request? next = null;
            (int Turn, bool IsHidden, int Length, long Age) nextRank = default;
            foreach (Request request in _waiting.Values.ToList())
            {
                int length = int.MaxValue;
                bool isShown = false, isTyping = false;
                foreach (Shown shown in request.Shown)
                {
                    if (!shown.Target.TryGetTarget(out object? target)
                        || Read(target, shown) is not { } text)
                    {
                        continue;
                    }
                    isShown |= text == shown.Text;
                    if (text == shown.Text && shown.Place != Place.Tooltip && text.Length < length && _screen.IsVisible(target))
                    {
                        length = text.Length;
                    }
                    // Text that appears letter by letter: only the whole line is worth translating.
                    isTyping |= text != shown.Text && text.StartsWith(shown.Text, StringComparison.Ordinal);
                }
                if (isTyping && !isShown)
                {
                    _waiting.Remove(request.Source);
                    continue;
                }
                bool isHidden = length == int.MaxValue;
                if (isHidden)
                {
                    length = GameText.IsLong(request.Source) ? 1 : 0;
                }
                // Failed ones go to the back, so that one text the app cannot answer does not stop the others.
                // After two tries even hidden texts go before a visible one.
                var rank = (request.Tries + (isHidden ? 1 : 0), isHidden, length, -request.Order);
                if (next == null || rank.CompareTo(nextRank) < 0)
                {
                    (next, nextRank) = (request, rank);
                }
            }
            return next;
        }
    }

    private async Task Ask(Request request, string part)
    {
        var watch = Stopwatch.StartNew();
        try
        {
            string answer = await GameText.Translate(part, Get).ConfigureAwait(false);
            _results.Enqueue((request, answer, "", watch.ElapsedMilliseconds));
        }
        catch (Exception error)
        {
            // Nobody waits for this task, so anything not reported here would stop all translation silently.
            _results.Enqueue((request, null, error.Message, watch.ElapsedMilliseconds));
        }
    }

    private async Task<string> Get(string text)
    {
        using HttpResponseMessage response = await _http.GetAsync(_url + Uri.EscapeDataString(text)).ConfigureAwait(false);
        string body = await response.Content.ReadAsStringAsync().ConfigureAwait(false);
        if (response.StatusCode >= HttpStatusCode.InternalServerError)
        {
            throw new HttpRequestException($"{(int)response.StatusCode} {body}");
        }
        return response.IsSuccessStatusCode ? body : text;
    }

    private void Finish(Request request, string? answer, string problem, long milliseconds)
    {
        lock (_gate)
        {
            _last = default;
            string source = request.Source;
            if (answer == null)
            {
                request.Tries++;
                // The app answers other texts, so this one will not get better.
                if (_connected == true && ++request.Failures == 3)
                {
                    _waiting.Remove(source);
                    Reject(source, "the app failed three times");
                }
                _retryAt = DateTime.UtcNow + _retryDelay;
                _retryDelay = TimeSpan.FromTicks(Math.Min(_retryDelay.Ticks * 2, TimeSpan.FromSeconds(15).Ticks));
                if (_connected != false)
                {
                    _screen.Log($"no translation ({problem}); showing the original text and trying again later");
                }
                _connected = false;
                return;
            }
            if (_connected != true)
            {
                _screen.Log($"connected to the app, first answer after {milliseconds} ms");
                // Tries while the app answered nothing say nothing about the texts.
                foreach (Request waiting in _waiting.Values)
                {
                    waiting.Tries = waiting.Failures;
                }
            }
            _connected = true;
            _retryDelay = _firstRetry;

            request.Parts[request.Answered++] = answer;
            if (request.Answered < request.Parts.Length)
            {
                return;
            }
            answer = string.Join('\n', request.Parts);
            // Braces in the translation of a text without any would be read as placeholders.
            bool unusable = answer == source || (!source.Contains('{') && (answer.Contains('{') || answer.Contains('}')));
            _answers[source] = unusable ? null : answer;
            if (++_translated <= 5 || _translated % 50 == 0)
            {
                _screen.Log($"{_translated} answers, {_waiting.Count} waiting, last took {milliseconds} ms: "
                    + (unusable ? $"kept {Shorten(source)}" : $"{Shorten(source)} -> {Shorten(answer)}"));
            }
            // Not always this request: a full queue drops old ones, which can be shown again meanwhile.
            if (!_waiting.Remove(source, out Request? done))
            {
                return;
            }
            foreach (Shown shown in done.Shown)
            {
                if (!shown.Target.TryGetTarget(out object? target) || Read(target, shown) != shown.Text)
                {
                    continue;
                }
                string text = Track(target, shown.Place, shown.Original, shown.Pieces);
                if (text != shown.Text)
                {
                    _screen.Write(target, shown.Place, text);
                }
            }
        }
    }

    private string? Read(object target, Shown shown)
    {
        string? text = _screen.Read(target, shown.Place);
        // shortcut: drawn text counts as still shown, so one that is drawn letter by letter is asked for many times.
        return text != null && shown.Place == Place.Drawn ? shown.Text : text;
    }

    private static bool HasLetter(string text)
    {
        foreach (char c in text)
        {
            if (char.IsLetter(c))
            {
                return true;
            }
        }
        return false;
    }

    /// <summary>Finds a piece that is not a part of a longer English word.</summary>
    private static int IndexOf(string text, string piece, int start)
    {
        while ((start = text.IndexOf(piece, start, StringComparison.Ordinal)) >= 0)
        {
            int end = start + piece.Length;
            if (!(start > 0 && char.IsAsciiLetterOrDigit(text[start - 1]) && char.IsAsciiLetterOrDigit(piece[0]))
                && !(end < text.Length && char.IsAsciiLetterOrDigit(text[end]) && char.IsAsciiLetterOrDigit(piece[^1])))
            {
                return start;
            }
            start++;
        }
        return -1;
    }

    private static string Replace(string text, string piece, string with)
    {
        for (int at = IndexOf(text, piece, 0); at >= 0; at = IndexOf(text, piece, at + with.Length))
        {
            text = string.Concat(text.AsSpan(0, at), with, text.AsSpan(at + piece.Length));
        }
        return text;
    }

    private static string Shorten(string text)
    {
        string line = text.ReplaceLineEndings(" ");
        return line.Length > 60 ? $"'{line[..60]}...'" : $"'{line}'";
    }
}
