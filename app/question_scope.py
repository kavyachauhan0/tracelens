"""Small, explicit question contract for the bounded descriptive workflow."""
import re


def requested_statistic(question, metric=None, boolean=False):
    text = question.lower()
    if metric:
        for name in {metric.lower(), metric.lower().replace("_", " ")}:
            text = text.replace(name, "measure")
    missing = bool(re.search(r"\b(missing|null|nonfinite|non-finite)\b", text))
    percent = bool(re.search(r"\b(percent\w*|proportion|fraction|rate)\b", text))
    if missing and (percent or re.search(r"\b(how many|count|number of|how much|total)\b",text)):
        return "missing_percent" if percent else "missing_count"
    if boolean and percent:
        return "mean"
    if boolean and re.search(r"\b(how many|count|number of|total|sum)\b",text):
        return "true_count"
    if re.search(r"\b(average|mean)\b", text):
        return "mean"
    if re.search(r"\b(median)\b", text):
        return "median"
    if re.search(r"\b(total|sum|combined)\b", text):
        return "total"
    if re.search(r"\b(how many|count|number of)\b", text):
        return "count"
    if re.search(r"\b(maximum|max|largest individual|highest individual)\b", text):
        return "maximum"
    if re.search(r"\b(minimum|min|smallest individual|lowest individual)\b", text):
        return "minimum"
    return "mean"


def unsupported_request(question):
    text = question.lower()
    if re.search(r"\b(forecast\w*|predict\w*|next (month|year|week)|future)\b", text):
        return "This demo does not fit predictive models or forecast future values. Ask for a current-data comparison or association instead."
    if re.search(r"\b(regression|p-values?|statistical significance|statistically significant|confidence intervals?|independent effect|holding .{1,40} constant)\b", text):
        return "This demo provides descriptive associations and composition benchmarks, not fitted regression, adjusted independent effects or significance tests."
    months = r"january|february|march|april|june|july|august|september|october|november|december"
    if re.search(r"\b("+months+r")\b|\b(in|during) may\b|\b(since|before|after|between) \d{4}|\b(over time|time trend|month.over.month|year.over.year|per month|daily trend|weekly breakdown)\b", text):
        return "This demo currently analyses all uploaded rows and does not apply date filters or time-series comparisons. Filter the CSV first, then ask about that subset."
    if re.search(r"[<>]=?\s*\d|\b(where|filtered|filter to|excluding|only records|only students|only tickets)\b", text):
        return "This demo does not apply row filters from the question. Upload a prefiltered CSV to analyse that subset."
    if re.search(r"\b(join|merge (the |these )?(tables|files|datasets)|percentile)\b", text):
        return "This bounded workflow does not perform automatic joins or arbitrary percentile queries. Use a prepared primary CSV and a supported summary or comparison."
    return None
