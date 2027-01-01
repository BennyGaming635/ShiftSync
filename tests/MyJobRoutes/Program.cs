var portal = new Uri("https://myrestaurant.mcdonalds.com.au/");
var roster = new Uri(portal, "/EmployeeSS/MyRoster/Index/123");
var punches = new Uri(portal, "/EmployeeSS/MyTimePunches/Index/123");
var newZealandRoster = new Uri("https://myrestaurant.mcdonalds.co.nz/EmployeeSS/MyRoster/Index/123");
var acceptance = new Uri(portal, "/EmployeeSS/ManualTimePunches/Index/123");

Check(MyJobPage.Roster, MyJobPages.Kind(roster));
Check(MyJobPage.Punches, MyJobPages.Kind(punches));
Check(MyJobPage.Unknown, MyJobPages.Kind(acceptance));
Check(roster, MyJobPages.Destination(portal, roster, punches, MyJobPage.Roster));
Check(punches, MyJobPages.Destination(portal, punches, roster, MyJobPage.Punches));
Check(portal, MyJobPages.Destination(portal, punches, punches, MyJobPage.Roster));
Check(portal, MyJobPages.Destination(portal, newZealandRoster, punches, MyJobPage.Roster));
Check(roster, MyJobPages.Destination(portal, null, roster, MyJobPage.Roster));
Check(portal, MyJobPages.Destination(punches, null, punches, MyJobPage.Roster));

Console.WriteLine("Roster and punch shortcuts stayed separate in all routing cases.");

static void Check<T>(T expected, T actual)
{
    if (!EqualityComparer<T>.Default.Equals(expected, actual))
        throw new InvalidOperationException($"Expected {expected}; received {actual}.");
}
