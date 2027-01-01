internal enum MyJobPage { Unknown, Roster, Punches }

internal static class MyJobPages
{
    internal static MyJobPage Kind(Uri? page)
    {
        if (page is null) return MyJobPage.Unknown;
        var segments = page.AbsolutePath.Split('/', StringSplitOptions.RemoveEmptyEntries);
        if (segments.Length < 2 || !segments[0].Equals("EmployeeSS", StringComparison.OrdinalIgnoreCase))
            return MyJobPage.Unknown;
        return segments[1].ToLowerInvariant() switch
        {
            "myroster" => MyJobPage.Roster,
            "mytimepunches" => MyJobPage.Punches,
            _ => MyJobPage.Unknown
        };
    }

    internal static Uri Destination(Uri portal, Uri? saved, Uri? current, MyJobPage kind)
    {
        foreach (var page in new[] { saved, current })
        {
            if (page is not null && page.Scheme == Uri.UriSchemeHttps && page.IdnHost == portal.IdnHost &&
                page.Port == 443 && page.UserInfo.Length == 0 && Kind(page) == kind)
                return page;
        }

        // A saved start URL may have pointed at the other screen. Return to
        // the portal landing page rather than treating it as a shortcut.
        return Kind(portal) == MyJobPage.Unknown ? portal : new Uri(portal.GetLeftPart(UriPartial.Authority));
    }
}
