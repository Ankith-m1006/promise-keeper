"""Tomorrow.io daily forecast. https://docs.tomorrow.io/reference/weather-forecast"""
import datetime as dt

from . import tool
from ._util import as_day, call, fail, tidy

# https://docs.tomorrow.io/reference/data-layers-weather-codes
SKY = {1000: "Clear, Sunny", 1100: "Mostly Clear", 1101: "Partly Cloudy", 1102: "Mostly Cloudy", 1001: "Cloudy", 2000: "Fog",
       2100: "Light Fog", 4000: "Drizzle", 4001: "Rain", 4200: "Light Rain", 4201: "Heavy Rain", 5000: "Snow", 5001: "Flurries",
       5100: "Light Snow", 5101: "Heavy Snow", 6000: "Freezing Drizzle", 6001: "Freezing Rain", 6200: "Light Freezing Rain",
       6201: "Heavy Freezing Rain", 7000: "Ice Pellets", 7101: "Heavy Ice Pellets", 7102: "Light Ice Pellets", 8000: "Thunderstorm"}


@tool("tomorrow_io", "read", "Weather forecast for a place on one of the next 5 days, for example before a trip or a visit.",
      {"place": "City name, postcode, or latitude,longitude", "day": "Date like 2027-01-31 (today if left out)"}, ["day"])
def weather_forecast(place, day=""):
    want = as_day(day) if day.strip() else dt.date.today()
    r = call("tomorrow_io", "GET", "/v4/weather/forecast", query={"location": place.strip(), "timesteps": "1d", "units": "metric"})
    where, days = r.get("location") or {}, {}
    for d in (r.get("timelines") or {}).get("daily") or []:
        # in the documented reply a day starts at 6 in the morning there, written in UTC: shift by longitude for the local date
        start = dt.datetime.strptime(d["time"][:19], "%Y-%m-%dT%H:%M:%S") + dt.timedelta(hours=round((where.get("lon") or 0) / 15))
        days[start.date()] = d.get("values") or {}
    if want not in days:
        raise fail("tomorrow_io", f"no forecast for {want}" + (f", only {min(days)} to {max(days)}" if days else ""))
    v = days[want]
    return tidy(place=where.get("name") or place.strip(), day=want.isoformat(), sky=SKY.get(v.get("weatherCodeMax")),
                low_c=v.get("temperatureMin"), high_c=v.get("temperatureMax"), rain_chance_percent=v.get("precipitationProbabilityMax"),
                rain_mm=v.get("rainAccumulationSum"), wind_max_m_s=v.get("windSpeedMax"),
                sunrise_utc=v.get("sunriseTime"), sunset_utc=v.get("sunsetTime"))
