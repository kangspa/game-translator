using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Net;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading.Tasks;

namespace GameTranslator;

/// <summary>What the translations need from the game. Free of Unity types, so it can be tested alone.</summary>
internal interface IScreen
{
    bool IsVisible(object target);

    /// <summary>Returns the text an element shows now, or null when it is gone.</summary>
    string? Read(object target);

    void Write(object target, string text);

    /// <summary>Whether the game's fonts have all letters of a translation.</summary>
    bool CanDraw(string text);

    void Log(string message);
}

/// <summary>
/// Finds the entries of the game's language files in the texts on screen, asks the app for them in the background,
/// and updates the screen when answers arrive. Entries are asked for as the game stores them, because that is how the
/// app knows their official translations. Text without any entry is a key name or a number and stays as it is.
/// All methods are for the game's main thread.
/// </summary>
internal sealed class Translations
{
    private const int RecentEntries = 256;
    private const int MaxWaiting = 1000;
    private const int MaxElements = 100;
    private const int MaxText = 6000;
    private const int Batch = 10;

    // Official texts are answered this fast. More of them may follow without waiting for the next frame.
    private const int InstantMilliseconds = 50;

    private static readonly Regex Page = new("(<h?page[^>]*>)");
    private static readonly Regex Tag = new("<[^<>]*>");
    private static readonly Regex Placeholder = new(@"\{\d[^{}]*\}");

    /// <summary>An entry as the game shows it. Fit makes the same change to the translation.</summary>
    private sealed class Form(string text, string source, Func<string, string>? fit = null, string[]? values = null)
    {
        public readonly string Text = text;
        public readonly string Source = source;
        public readonly Func<string, string>? Fit = fit;
        public readonly string[] Values = values ?? [];
    }

    private sealed class Shown(object target, string original, List<Form> forms)
    {
        public readonly WeakReference<object> Target = new(target);
        public readonly string Original = original;
        public readonly List<Form> Forms = forms;
        public string Text = original;
    }

    private sealed class Request(string source)
    {
        public readonly string Source = source;
        public readonly List<Shown> Shown = [];
        public long Order;
        public int Tries;
        public int Failures;
    }

    private readonly IScreen _screen;
    private readonly string _url;
    private readonly Dictionary<string, Form> _forms = [];
    private readonly List<(Regex Pattern, string Source)> _templates = [];
    private readonly List<Form> _recent = [];

    // null: the app has no translation, so the original stays.
    private readonly Dictionary<string, string?> _answers = [];
    private readonly HashSet<string> _outputs = [];
    private readonly Dictionary<string, Request> _waiting = [];

    // A result without a source ends a batch.
    private readonly ConcurrentQueue<(string? Source, string? Answer, string Problem, long Milliseconds)> _results = new();
    private readonly TimeSpan _firstRetry;
    private TimeSpan _retryDelay;
    private DateTime _retryAt;
    private long _order;
    private bool _busy;
    private bool? _connected;
    private int _translated;

    public Translations(IScreen screen, string target, int port, TimeSpan? firstRetry = null)
    {
        _screen = screen;
        _url = $"http://127.0.0.1:{port}/translate?from=auto&to={target}&text=";
        _retryDelay = _firstRetry = firstRetry ?? TimeSpan.FromSeconds(5);
        if (target != "en")
        {
            // The line above an area's name. The game's own Korean, Japanese and Chinese leave it empty.
            _answers["The"] = "";
        }
    }

    /// <summary>Remembers an entry of the game's language files, which can be on screen soon.</summary>
    public void AddEntry(string entry)
    {
        string source = entry.Replace("<br>", "\n");
        if (!HasLetter(source))
        {
            return;
        }
        _recent.RemoveAll(form => form.Source == source);
        Add(new Form(source, source));
        if (source.Contains('\n'))
        {
            // Labels with a single line.
            Add(new Form(source.Replace("\n", " "), source, answer => answer.Replace("\n", " ")));
            Add(new Form(source.Replace("\n", ""), source, answer => answer.Replace("\n", " ")));
        }
        if (source.Contains("<page>"))
        {
            // Quest descriptions.
            Add(new Form(source.Replace("<page>", "\n"), source, answer => answer.Replace("<page>", "\n")));
        }
        _recent.RemoveRange(0, Math.Max(0, _recent.Count - RecentEntries));

        void Add(Form form)
        {
            if (!_forms.ContainsKey(form.Text))
            {
                _forms[form.Text] = form;
                if (Placeholder.IsMatch(form.Text))
                {
                    string pattern = Regex.Replace(Regex.Escape(form.Text), @"\\\{(\d)[^{}]*\}", "(?<v$1>.+?)");
                    _templates.Add((new Regex($@"\A{pattern}\z", RegexOptions.Singleline), form.Source));
                }
            }
            _recent.Add(form);
        }
    }

    /// <summary>Returns what to show for a text that reaches the screen, and asks for missing translations.</summary>
    public string Show(object target, string text)
    {
        if (string.IsNullOrEmpty(text) || text.Length > MaxText || !HasLetter(text) || _outputs.Contains(text))
        {
            return text;
        }
        return Find(text) is { } forms ? Track(new Shown(target, text, forms)) : text;
    }

    /// <summary>Applies answers and sends the next requests. Call this once per frame.</summary>
    public void Pump()
    {
        while (_results.TryDequeue(out var result))
        {
            if (result.Source == null)
            {
                _busy = false;
            }
            else
            {
                Finish(result.Source, result.Answer, result.Problem, result.Milliseconds);
            }
        }
        if (_busy || _waiting.Count == 0 || DateTime.UtcNow < _retryAt)
        {
            return;
        }
        List<string> next = Next();
        _busy = true;
        Task.Factory.StartNew(() => Ask(next), TaskCreationOptions.LongRunning);
    }

    /// <summary>Returns the entries a text consists of, or null if it has none.</summary>
    private List<Form>? Find(string text)
    {
        if (_forms.TryGetValue(text, out Form? whole))
        {
            return [whole];
        }
        foreach ((Regex pattern, string source) in _templates)
        {
            Match match = pattern.Match(text);
            if (match.Success)
            {
                string[] values = Enumerable.Range(0, 10).Select(i => match.Groups[$"v{i}"].Value).ToArray();
                return [new Form(text, source, null, values)];
            }
        }
        var found = new List<Form>();
        string rest = text;
        foreach (Form form in _recent.Where(form => form.Text.Length < text.Length && IndexOf(text, form.Text, 0) >= 0)
            .OrderByDescending(form => form.Text.Length))
        {
            string without = Replace(rest, form.Text, "\0");
            if (without != rest)
            {
                rest = without;
                found.Add(form);
            }
        }
        // Next to other words an entry can be half a sentence, or there by chance.
        return found.Count == 0 ? null : HasLetter(Tag.Replace(rest, "")) ? [new Form(text, text)] : found;
    }

    /// <summary>Returns the text of an element with its entries translated, and waits for those that are not.</summary>
    private string Track(Shown shown)
    {
        var missing = new List<string>();
        string text = shown.Original;
        foreach (Form form in shown.Forms)
        {
            if (Render(form, missing) is { } translated)
            {
                text = Replace(text, form.Text, translated);
            }
        }
        shown.Text = text;
        shown.Target.TryGetTarget(out object? target);
        foreach (string source in missing)
        {
            if (!_waiting.TryGetValue(source, out Request? request))
            {
                _waiting[source] = request = new Request(source);
            }
            request.Order = ++_order;
            request.Shown.RemoveAll(other => !other.Target.TryGetTarget(out object? seen) || seen == target);
            request.Shown.Add(shown);
            if (request.Shown.Count > MaxElements)
            {
                request.Shown.RemoveAt(0);
            }
        }
        if (_waiting.Count > MaxWaiting)
        {
            _waiting.Remove(_waiting.Values.OrderBy(request => request.Order).First().Source);
        }
        if (text != shown.Original)
        {
            if (_outputs.Count > 5000)
            {
                _outputs.Clear();
            }
            _outputs.Add(text);
        }
        return text;
    }

    /// <summary>Returns the translation of an entry, or null if the original has to stay for now or for good.</summary>
    private string? Render(Form form, List<string> missing)
    {
        // A value is often an entry too: "Use {0}?" with the name of an item.
        string?[] values = form.Values.Select(value => _forms.TryGetValue(value, out Form? entry) ? Answer(entry) : value)
            .ToArray();
        string? answer = Answer(form);
        if (answer == null || values.Contains(null))
        {
            return null;
        }
        return values.Length == 0 ? answer : string.Format(answer, values);

        string? Answer(Form entry)
        {
            if (!_answers.TryGetValue(entry.Source, out string? found))
            {
                missing.Add(entry.Source);
                return null;
            }
            if (found == null)
            {
                return entry == form ? null : entry.Text;
            }
            return entry.Fit == null ? found : entry.Fit(found);
        }
    }

    /// <summary>Picks the shortest texts on the screen, or else the newest ones. Failed ones go to the back, so that one
    /// text the app cannot answer does not stop the others.</summary>
    private List<string> Next()
    {
        return _waiting.Values.Select(request => (Request: request, IsVisible: request.Shown.Any(IsVisible)))
            .OrderBy(item => item.IsVisible ? 0 : 1)
            .ThenBy(item => item.Request.Tries)
            .ThenBy(item => item.IsVisible ? item.Request.Source.Length : 0)
            .ThenByDescending(item => item.Request.Order)
            .Take(Batch).Select(item => item.Request.Source).ToList();

        bool IsVisible(Shown shown) => shown.Target.TryGetTarget(out object? target)
            && _screen.Read(target) == shown.Text && _screen.IsVisible(target);
    }

    private void Ask(List<string> sources)
    {
        foreach (string source in sources)
        {
            var watch = Stopwatch.StartNew();
            try
            {
                string answer = Translate(source);
                _results.Enqueue((source, answer, "", watch.ElapsedMilliseconds));
            }
            catch (Exception error)
            {
                // Nobody waits for this task, so anything not reported here would stop all translation silently.
                // Mono's messages have line breaks.
                _results.Enqueue((source, null, Regex.Replace(error.Message, @"\s+", " "), watch.ElapsedMilliseconds));
                break;
            }
            // Something newer may be on screen by now.
            if (watch.ElapsedMilliseconds > InstantMilliseconds)
            {
                break;
            }
        }
        _results.Enqueue((null, null, "", 0));
    }

    private string Translate(string source)
    {
        string answer = Get(source);
        if (answer != source || !Page.IsMatch(source))
        {
            return answer;
        }
        // A conversation can be too long for the model, but its pages are not.
        return string.Concat(Page.Split(source).Select(part => part.StartsWith("<") || !HasLetter(part) ? part : Get(part)));
    }

    // Not HttpClient: this has everything needed in the game's own System.dll.
    private string Get(string text)
    {
        var request = (HttpWebRequest)WebRequest.Create(_url + Uri.EscapeDataString(text));
        request.Proxy = null;
        // The app holds requests for up to 130 seconds until the player has picked a game.
        request.Timeout = request.ReadWriteTimeout = 150_000;
        try
        {
            using WebResponse response = request.GetResponse();
            return ReadAll(response);
        }
        catch (WebException error) when (error.Response is HttpWebResponse)
        {
            using var response = (HttpWebResponse)error.Response;
            if (response.StatusCode >= HttpStatusCode.InternalServerError)
            {
                throw new IOException($"{(int)response.StatusCode} {ReadAll(response)}");
            }
            return text;
        }

        static string ReadAll(WebResponse response)
        {
            using var reader = new StreamReader(response.GetResponseStream(), Encoding.UTF8);
            return reader.ReadToEnd();
        }
    }

    private void Finish(string source, string? answer, string problem, long milliseconds)
    {
        if (answer == null)
        {
            if (_waiting.TryGetValue(source, out Request? failed))
            {
                failed.Tries++;
                // The app answers other texts, so this one will not get better.
                if (_connected == true && ++failed.Failures == 3)
                {
                    _waiting.Remove(source);
                    _answers[source] = null;
                    _screen.Log($"kept the original, the app failed three times: {Shorten(source)}");
                }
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
        }
        _connected = true;
        _retryDelay = _firstRetry;

        string? problemWithAnswer = answer == source ? "no translation"
            : string.IsNullOrWhiteSpace(answer) ? "empty answer"
            : Placeholders(answer) != Placeholders(source) ? "placeholders differ"
            : !_screen.CanDraw(answer) ? "the game's font lacks a letter of the translation"
            : null;
        _answers[source] = problemWithAnswer == null ? answer : null;
        if (++_translated <= 5 || _translated % 50 == 0 || (problemWithAnswer != null && answer != source))
        {
            _screen.Log($"{_translated} answers, {_waiting.Count} waiting, last took {milliseconds} ms: {Shorten(source)}"
                + (problemWithAnswer == null ? $" -> {Shorten(answer)}" : $" kept, {problemWithAnswer}"));
        }
        if (!_waiting.TryGetValue(source, out Request? done))
        {
            return;
        }
        _waiting.Remove(source);
        foreach (Shown shown in done.Shown)
        {
            if (shown.Target.TryGetTarget(out object? target) && _screen.Read(target) == shown.Text)
            {
                string before = shown.Text;
                string text = Track(shown);
                if (text != before)
                {
                    _screen.Write(target, text);
                }
            }
        }
    }

    private static string Placeholders(string text) =>
        string.Concat(Placeholder.Matches(text).Select(match => match.Value).Distinct().OrderBy(value => value));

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

    /// <summary>Finds a piece that is not a part of a longer word in Latin letters.</summary>
    private static int IndexOf(string text, string piece, int start)
    {
        while ((start = text.IndexOf(piece, start, StringComparison.Ordinal)) >= 0)
        {
            int end = start + piece.Length;
            if (!(start > 0 && IsLatin(text[start - 1]) && IsLatin(piece[0]))
                && !(end < text.Length && IsLatin(text[end]) && IsLatin(piece[^1])))
            {
                return start;
            }
            start++;
        }
        return -1;

        static bool IsLatin(char c) => c < '\u0250' && char.IsLetterOrDigit(c);
    }

    private static string Replace(string text, string piece, string with)
    {
        for (int at = IndexOf(text, piece, 0); at >= 0; at = IndexOf(text, piece, at + with.Length))
        {
            text = text[..at] + with + text[(at + piece.Length)..];
        }
        return text;
    }

    private static string Shorten(string text)
    {
        string line = text.Replace('\r', ' ').Replace('\n', ' ');
        return line.Length > 60 ? $"'{line[..60]}...'" : $"'{line}'";
    }
}
