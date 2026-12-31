using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;
using System.Threading.Tasks;

namespace GameTranslator;

/// <summary>Tells the words of a game text from its markup, and prepares texts for the app.</summary>
internal static partial class GameText
{
    // The model cuts off answers that are much longer than this many Chinese characters.
    private const int LongText = 300;

    // {Name:formatter:options}, where the options can hold more placeholders.
    [GeneratedRegex(@"\{(?>[^{}]+|\{(?<open>)|\}(?<-open>))*(?(open)(?!))\}")]
    private static partial Regex Placeholder();

    [GeneratedRegex(@"\[img\b[^\]]*\].*?\[/img\]|\[/?[A-Za-z][^\[\]]*\]|</?[A-Za-z#][^<>]*>|\\n", RegexOptions.Singleline)]
    private static partial Regex Tag();

    [GeneratedRegex(@"(\{[^{}]*\}|\[[^\[\]]*\]|<[^<>]*>)|\d+(?:[.,:]\d+)*")]
    private static partial Regex Number();

    // A tree arrow or a bullet before a label. Not in longer texts, where the other lines have their own.
    [GeneratedRegex(@"^[\p{P}\p{S}-[\[\](){}<>]]+\s+(?=[^\n]+$)")]
    private static partial Regex Bullet();

    public static string WithoutBullet(string text) => Bullet().Replace(text, "");

    /// <summary>Returns the words of a text without its placeholders and tags.</summary>
    public static string Words(string text) => Tag().Replace(Placeholder().Replace(text, " "), " ");

    /// <summary>Replaces numbers with {n0}, {n1}, ... so that a counter on screen is one text.</summary>
    public static string TakeNumbers(string text, out List<string> numbers)
    {
        var found = new List<string>();
        string result = Number().Replace(text, match =>
        {
            if (match.Groups[1].Success)
            {
                return match.Value;
            }
            found.Add(match.Value);
            return $"{{n{found.Count - 1}}}";
        });
        numbers = found;
        return result;
    }

    public static string PutNumbers(string text, List<string> numbers)
    {
        for (int i = 0; i < numbers.Count; i++)
        {
            text = text.Replace($"{{n{i}}}", numbers[i]);
        }
        return text;
    }

    public static bool IsLong(string text) => text.Length > LongText;

    /// <summary>Cuts a long text into its lines, which can be translated one at a time.</summary>
    public static string[] Cut(string text)
    {
        bool cut = IsLong(text) && !Placeholder().Matches(text).Any(placeholder => placeholder.Value.Contains('\n'));
        return cut ? text.Split('\n') : [text];
    }

    public static async Task<string> Translate(string text, Func<string, Task<string>> ask)
    {
        // The app returns answers without the spaces and line breaks around them.
        string trimmed = text.Trim();
        return trimmed.Any(char.IsLetter)
            ? text.Replace(trimmed, (await ask(trimmed).ConfigureAwait(false)).Trim())
            : text;
    }
}
