# Digital_meter with Car Charging

> **This repository is no longer maintained.** Its meter reading and car
> charging have been integrated into another home-control system, where they
> are developed further. The program and this README are kept as they were last
> changed, in December 2026.

Digital Meter Application for Belgian e-Meters.

Is a standalone application that reads the digital meter and calculates the cost of electricity, gas and water based on the rates in the file `src/rates.json`.

A second application is included: the car charging application. It gives each charge cable its current so that the house stays under the quarter-hour peak of the month,
and it serves a page to enter how much a car needs and by when.

Both run on the same Raspberry Pi. Charge cables that are supported: NRGkick Gen2 and the Shelly Top AC Portable EV Charger.

# Digital Meter Application

## check if your P1 port is working

You need to request fluvius to activate the P1 port on your meter via myfluvius.be.

On a Sagemcom XT211, look for an arrow above symbol 8 on the meter display to confirm that the user ports are active.

It streams the data every second on high serial speed on the port P1 (below the yellow cover). 

## Connection to the meter

- USB to TTL Serial Cable - Debug / Console Cable for Raspberry Pi

The connection to the meter is done through a USB to TTL Serial Cable. The cable is connected to the meter and to the Raspberry Pi. 
The Raspberry Pi is connected to the internet through a network cable or through WiFi.

![cable.png](./docs/cable.png)

serial_port = '/dev/ttyUSB0' by default.

Should the cable be connected to another port, you can find the port by running the following command:

```bash
ls /dev/ttyUSB*
```

Should you need to change it, edit the file `src/settings.py`.

The P1 connection runs at 115,200 baud. If you need a USB extension, use a short, shielded cable.

# Screen Output

![dm tmux session](./docs/screen_shot.jpg)

The screen output are panels created by rich and updated every second. 

The panels are as follows:
1. The top panel shows the current date and time as received from the meter.
2. The Rate panel left shows the active rates for electricity, gas and water in magenta, the inactive rates in cyan.
3. Below the Usage panel the consumption and cost for electricity, gas and water, highlighted green for the active rate for a few days in the past and for day, week, month and year period.
4. The Monthly Peak panel shows the month peak power for electricity as reported by the meter, current and past.
5. The left bottom panel Quarters Peak shows the current quarter peak power for electricity as reported by the meter, and the forecasted peak power for the quarter against the month peak power, highlighted in red if a new monthly peak is in the make.  
6. Finally, The right side panel Telegram shows the last processed meter telegram contents.

The Quarters Peak panel is important for energy management.
The gap is the amount of power that can be used before the peak power is reached OR the amount the current quarter risks to overshoot the current month peak.
This is crucial input for managing energy storage and consumption.
The quarter progress is highlighted in a red bar.   

Another tmux session is created with the logging output of the application:

![log tmux session](./docs/screen_log2.jpg)



# Car Charging Application

The second application, the `ev` session, decides how much current each charge cable gets.
It asks the digital meter application for the house power and the month peak, and it reads and sets the charge cables over their local api.

## The rule

- A car that is plugged in always gets the minimum of 6 A. No car accepts less on an AC cable; on three phases that is 4.1 kW.
- It gets more as long as the whole house, cables included, stays under the quarter-hour peak of the month.
  Switch on the oven and the car gets less, switch it off and the car gets more again.
- With an end time, the end time goes first: the cable gets what is needed to be ready in time, also when that goes over the month peak.
- A car waits for the night rate, unless "Start now" is chosen on the entry page. The meter tells which rate counts, so weekends and holidays follow by themselves.
  Without an end time the car charges in the night rate only. With an end time it charges from the start of the night rate until it is ready,
  and it starts earlier when waiting longer would make it late.
- Without values from the meter a car charges at the minimum. A silence shorter than a minute, as at a restart, changes nothing on the cables.
- A cable never gives more than the car takes, and all cables together never more than the supply.
- When the amount that was asked is charged, the cable is paused. A car that stops by itself, because its own charge target is reached, is noticed and shown.

Two cables on one car do not charge together: the first one charges.

## What the car does not tell

A charge cable knows that a car is connected and how much current it takes, and nothing else.
The battery level and the charge that is needed stay in the car.

Who designed that there is no communication between the car and the cable other than the maximum current and the stop?
The car knows its battery level, the cable knows the power that is available, and they do not talk.

Earlier versions tried to read the car over the internet, with Smartcar and with Audi Connect. Both need accounts, tokens and a cloud that is in the way.
Typing in the battery level on the entry page is simpler and works for every car.

## The charge cables

| Cable | Current | Measures power | Local api |
|---|---|---|---|
| NRGkick Gen2 | 6 to 32 A | yes | json over http, to switch on in the NRGkick app |
| Shelly Top AC Portable EV Charger | 6 to 16 A | no | Shelly RPC over http |

![nrgkick.jpg](./docs/nrgkick.jpg)

For the NRGkick the Local API must be enabled: in the NRGkick app select Extended and press the Local API button, and choose the json variant.

![nrgkick_app.jpg](./docs/nrgkick_app.jpg)

The api has 3 endpoints: `/info`, `/control` and `/values`. The control endpoint is all there is to steer the cable:

```json
{
    "current_set": 0,    # charge current in ampere
    "charge_pause": 0,   # 0=charge, 1=pause
    "energy_limit": 0,   # energy limit in Wh (Watt Hours)
    "phase_count": 3     # 1=1 phase, 2=2 phase, 3=3 phase
}
```

The Shelly cable has no power measurement, the controller takes the current it has set as what the car uses.
Another type of cable needs a small class in `src/ev_app/cables.py` that can read the cable, set its current and pause it.

## The entry and status page

The `ev` session serves one page for phone, PC and wall display: `http://<the raspberry pi>:8082`

It shows the month peak, the quarter-hour so far and the house power, and per cable what it does, what is charged in this session,
what is still to charge, the time left and the moment the car is ready. The time left follows the house: it gets longer when the house uses more.

Press "Set charge" on a cable with a car plugged in and type on the keypad of the page:

- for a car of the settings: what the battery has now and the percentage to charge to
- for another car: the kWh to add, or nothing to charge until the car stops
- ready by: the end time as 4 digits, 0700 is 7 in the morning; leave it empty to stay under the month peak
- "Wait for the night rate" or "Start now"; waiting is what the page starts with

Without an entry a car waits for the night rate and then charges by the rule until it stops by itself. Unplugging the car ends the entry.

On a Shelly Wall Display the page is shown through the Home Assistant app of its app store: enter the address of the page as the server, once.
The controller answers the sign-in of that app (`src/ev_app/display_app.py`), so the app keeps the server and opens the page by itself after a restart of the display.
There is no real sign-in: the page has no login. What the app asked is in the log of the controller.

## Settings of the car charging

In `src/settings.py`:

- `cable_info`: the cables, with their type, address and maximum current
- `cars`: the cars for the entry page, with the usable battery in kWh, the charge target set in the car and the current the car takes
- `charge_info`:
  - `control`: `False` only shows what would be set, `True` sets current and pause on the cables. Start with `False` and look at the plan first.
  - `night_rate`: `True` lets a car wait for the night rate unless "Start now" is chosen, `False` for a contract without night rate
  - `supply_amps`: what all cables together may take
  - `peak_floor_kw`: the month peak counts from this level (2.5 kW is billed anyway)
  - `margin_kw`: how far to stay under the month peak
  - `contingency`: durations are shown, and end times planned, this much longer
  - `efficiency`: the part of what the cable gives that ends up in the battery
  - `page_port`: the port of the entry and status page

Look at the controller with `tmux a -t ev`. Its log is `log_ev.log`, a file per day: the entries of the page, every change of reason per cable,
what is set on the cables, and what the home control system is told. Follow it with `tail -f log_ev.log`.

# Management of Energy Storage

Energy storage through batteries allows us to store energy when it is cheap and use it when it is expensive. 
Vehicle to Grid (V2G) can be used to store energy in your electric vehicle and use it when needed and act as a battery.

This occurs in the following 3 situations in Belgium:
- Your solar production is higher than your consumption, and you want to store the excess energy to use yourself.
- You can leverage the difference between the day and night rate for electricity.
- Peak power use can be reduced by using stored energy.

In case spot prices are used, the application can be extended to use the lowest spot prices to charge the batteries and the highest spot prices to discharge the batteries.

This "brokering" can be done by a smart energy contract. 

Specific for Belgium, installing a battery has consequences:
- you have to do an attestation of your installation after you update the schematics of your electrical installation
- you can only use a certified battery
- you have to limit the power output of the battery to 10kW for 3 phases and 5kW for 1 phase
- and you have to announce the installation on myfluvius.be 
- and your energy supplier has put your meter in "meetregime 3" (frequent metering) and you might have to pay a fee for this, then get dynamic pricing enabled.

![fluvius.png](./docs/fluvius.png)

Most batteries are not certified for Belgium, so you have to check with the manufacturer if the battery is certified for Belgium.

And most suppliers come with their own energy management system, not adapted for the spot pricing and peak capacity in Belgium.

# How the applications talk

- The car charging application asks the digital meter application for the live values (house power, quarter-hour so far, month peak) with `GET /meter` on the port of the websocket server. Only the machine itself gets an answer.
- The digital meter application sends its values to the home control system over a websocket, see "Websocket Server and Client".
- Both run on the same Raspberry Pi, each in its own tmux session, started by one service.

# Installation

The installation on a Raspberry Pi is done by a script. The terminal manager TMUX is used to run the application in the background and to give each part its own screen, the script installs it.

1. Write the latest Raspberry Pi OS (the Lite version is enough) to the SD card with Raspberry Pi Imager, boot and log in.
2. Get the source and run the install script, as the user that will run the application (not as root):

```bash
sudo apt-get install -y git
git clone https://github.com/rudyvan/digital_meter.git
cd digital_meter
./scripts/install.sh --os-upgrade
```

The script can be run again at any time. It does the following:

- brings the system packages to their latest version (only with `--os-upgrade`) and installs tmux, git and curl
- gives the user access to the serial port of the P1 cable (group dialout, active after the next login)
- installs [uv](https://docs.astral.sh/uv/), and with it the python version of the file `.python-version` and the packages of `requirements.txt`, in the folder `.venv` of the project
- installs the service `digital-meter`, which starts the application in its tmux sessions at boot

It does not move an existing system to a new major release of Raspberry Pi OS, for that write a fresh SD card.

3. Start the application, or reboot:

```bash
sudo systemctl start digital-meter
```

| What | Command |
|---|---|
| start, stop or restart the application | `sudo systemctl start digital-meter` (or `stop`, `restart`) |
| update to the newest source and packages, then restart | `./scripts/update.sh` |
| the same, and update all system packages | `./scripts/update.sh --os` |
| rebuild only the python environment | `./scripts/install.sh --python-only` |

The application is kept running by `scripts/run_forever.sh`: when it stops on a problem it is started again, a little later each time when it keeps failing right at the start.

## Your own settings

`src/settings.py` holds the settings. Put the ones of your installation (addresses, serial numbers) in a file `settings_local.py` next to it: every name defined there replaces the one in `settings.py`, and the file is not sent to git. For example:

```python
serial_port = '/dev/ttyUSB1'
```

## Coming from the previous way of installing

Earlier versions were started by a line in the crontab (`@reboot .../startup_cron.sh`) and used pyenv. After running `./scripts/install.sh`:

- the script removes the `@reboot` line from the crontab itself (the crontab as it was is kept in a file in the home folder), so the application is not started twice
- the pyenv lines in `.bashrc` are no longer needed
- `do.sh`, `do_py.sh` and `startup_cron.sh` are no longer in the project, the scripts in `scripts/` replace them

## Output on a display connected to the Raspberry Pi

Should you want to show the output to a display connected to your raspberry pi at boot? 

First activate automatic login:

```bash
sudo raspi-config
```

Then go to System Options -> Boot / Auto Login -> Command Autologin

Then edit your .profile file in the home directory of the user pi:

```bash
sudo nano /home/pi/.profile
```

and add the following lines at the end of the file:

```bash
# added script
cd $HOME/digital_meter
# Check if the session exists, discarding output
# We can check $? for the exit status (zero for success, non-zero for failure)
tmux has-session -t dm 2>/dev/null
if [ $? != 0 ]; then
    tmux new-session -ds dm
fi
# Attach to created session
tmux a -t dm
```

Finish with `Ctrl+x`, `y` and `enter`.

When you reboot the raspberry pi, the application will start automatically in the tmux window "dm" and you can view the output on the display.
if you log out, the application will automatically login and bring you back.

The application is started in a tmux environment, which allows to run the application in the background and to view the application on another terminal.
To view the application on another terminal, login (f.e. through ssh), then run the following command:

```bash
tmux a -t dm

or to attach to the electrical vehicle management application:

tmux a -t ev 

or to attach to the logging output of the application:

tmux a -t log
```

or alternatively use Ctrl+b followed by '(' or ')' to switch between the different tmux panes, where the log pane becomes also visible.

To detach from the tmux environment, press `Ctrl+b` followed by `d`.
Some other keys to use in tmux:
- `Ctrl+b` followed by `c` to create a new window
- `Ctrl+b` followed by `n` to switch to the next window
- `Ctrl+b` followed by `p` to switch to the previous window
- `Ctrl+b` followed by `&` to close the current window
- `Ctrl+b` followed by `[` to start scrolling mode
- `Ctrl+b` followed by `]` to paste copied text
- `Ctrl+b` followed by `?` to get help
- `Ctrl+b` followed by `:` to enter a command
- `Ctrl+b` followed by `x` to close the current pane
- `Ctrl+b` followed by `(` to visit the previous pane -> previous app 
- `Ctrl+b` followed by `)` to visit the next pane -> next app
- `Ctrl+b` followed by `d` to detach from the tmux environment

The application will continue when you detach from the tmux environment, but you will not see the output.
The application will stop when you close the current pane.

## Running the application - manual

To run the application manually, without the service, stop the service and start it with the python of the project:

```bash
sudo systemctl stop digital-meter
.venv/bin/python -m src.dm
```

## Tests

```bash
uv pip install --python .venv/bin/python -r requirements-dev.txt
.venv/bin/python -m pytest
```

## Remotely Accessing the application

To view the application on another terminal, login (f.e. through ssh), then run the following command:

```bash
tmux a -t dm
```
  
or attach to another tmux pane as explained before.

## Customisation

The rates used in the application are example the rates for a Belgian utility provider. 
To change the rates, edit the file `src/rates.json`. 
The file contains the rates for the different periods of the day for electricity, gas and water.


```json
{
  "Gas": {"+": 1.576, "cnv": ["kWh", 11.510]},
  "Water": {"+": 6.1},
  "Electricity": {"+": {"Day": 0.4, "Night": 0.3},
                  "-": {"Day": 0.1, "Night": 0.1}}
}
```

## Websocket Server and Client

Each application has a websocket server and client to stream to receive commands or to forward the data.
The server is started by the application and listens on the port as specified in socket_info.

One can install a socket client on another machine to receive / test the responses from the application.

Configure a remote machine to receive the data by installing the websockets package, and making sure the ip address and port are correcty specified in socket_info.

In the current application, the socket_info is specified in `src/settings.py` and the programming is bespoke in my_socket.py.

Make the socket_info empty in `src/settings.py` to disable the socket server and client.

```bash
python -m websockets  ws://PI-DM:8080/ws
```

Anything you type will be sent to the server and the server will respond with the data.

## log, history and pickle files

The application writes a log file (log_info.log) in the log directory with debug, info and error traces.

At the end of each day, the application writes a json file with usage, cost and the logfile to the history directory, overwriting the files with the same date_prefix one year earlier.

No cleaning is needed as only 365 * 2 files are kept.

Object and data for cost calculation are stored in a pickle file in the root of the project.

The meter sends its data every second. To spare the SD card, the pickle file and its readable copy `data.json` (both in the root of the project) are written once a minute, and directly at a new day, a new day peak and when the application stops. Nothing is lost when the power fails in between: the file holds the meter totals of the last saved reading, so the first reading after a restart covers the gap.

If you need to start fresh or changed objects, delete the pickle file, it will also happen if the pickle file is corrupted.

## Authors

* **Rudy Vandenberghe** - *Initial work* - [rudyvan]

# License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

