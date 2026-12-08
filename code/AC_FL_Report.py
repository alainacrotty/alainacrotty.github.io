################################################################################################################################################################################################
# 1) Set up: imports, data upload, indicator selection, labels and dictionary

import numpy as np
import pandas as pd
import seaborn as sns
import matplotlib.pyplot as plt
from scipy import stats

gfData = pd.read_csv("GFDDDATA.csv")
waData = pd.read_csv("WB_CWON.csv")

#Selection of the indicators of interest from both datasets

gfIndicators = [
  'GFDD.EI.01',
  'GFDD.SI.01',
  'GFDD.DI.01',
  'GFDD.EM.01',
  'GFDD.SM.01',
  'GFDD.DM.01'
]

waIndicators = [
  'WB_CWON_NW_TOW',
  'WB_CWON_NW_NFL']


gfLabels = [
  'Bank Efficiency',
  'Bank Stability',
  'Bank Depth',
  'Market Efficiency',
  'Market Stability',
  'Market Depth'
]

gfLongLabels = [
  'Bank Efficiency (Net Interest Margin)',
  'Bank Stability (Z-Score)',
  'Bank Depth (Private Credit/GDP)',
  'Market Efficiency (Turnover Ratio)',
  'Market Stability (Price Volatility)',
  'Market Depth (Stock Market Capitalization)'
]

gfLabelsDict = dict(zip(gfIndicators, gfLabels)) 
gfLongLabelsDict = dict(zip(gfIndicators, gfLongLabels))

################################################################################################################################################################################################
# 2) Subset GFDD data

gfNoncountries = pd.unique(gfData.loc[0:1070,'Country Code']).tolist() #rows 0-1080 had groups of countries based on things like region, so these codes are selected(removed below) from the data frame to compare countries only. used gemini here to add the .to_list() (sic, was actually tolist()), because .query below was failing without it https://stackoverflow.com/questions/19960077/how-to-filter-pandas-dataframe-using-in-and-not-in-like-in-sql; https://pandas.pydata.org/pandas-docs/stable/reference/api/pandas.unique.html

gfSubset = gfData[gfData['Indicator Code'].isin(gfIndicators) & ~gfData['Country Code'].isin(gfNoncountries)] #data is subset based on the row having (1) one of the indicators of interest and (2) not containing one of the noncountry indicator codes

gfSubset = gfSubset.drop(columns=["Country Name", "Indicator Name"]) #unneccesary columns are dropped

################################################################################################################################################################################################# 
# 3) Subset Wealth Accounting data

#Country codes cleaned up so they match both the GFDD column header and value format
waData['Country Code'] = waData['REF_AREA'].str.split(':').str[0].str.strip() 

#Indicator and currency of interest selection
waData['Indicator Code'] = waData['INDICATOR'].str.split(':').str[0].str.strip()
waData['Unit'] = waData['UNIT_MEASURE'].str.split(':').str[0].str.strip()

indCurr = (
  waData['Indicator Code'].isin(waIndicators) &
    (waData['Unit'] == 'USD_CUR')) #use current rather than chained because wa indicators will only be used for ratio/share

#Sex, Age, and Urbanization split so male/female-, age-, and urbanisation-split rows can be removed
waData['Sex'] = waData['SEX'].str.split(':').str[0].str.strip()
waData['Age'] = waData['AGE'].str.split(':').str[0].str.strip()
waData['Urbanization'] = waData['URBANISATION'].str.split(':').str[0].str.strip()

#Comparison type of interest (per capita) selection
waData['Comp Type'] = waData['COMP_BREAKDOWN_1'].str.split(':').str[0].str.strip() 
waCompType = ['WB_CWON_PC'] 

#Condition build
waCondition = ( 
  indCurr #correct indicator and currency
  & (waData[['Sex', 'Age', 'Urbanization']] == '_T').all(axis=1) #only the rows with all sexes, not split by ages, and not different urbanisation statuses. #debugged using gemini, .all() makes it so this condition is one true/false output rather than 3 separate
  & waData['Comp Type'].isin(waCompType)) #only taking the per capita measures

colsNeeded = [
  'Country Code',
  'Indicator Code',
  'TIME_PERIOD',
  'OBS_VALUE']

waSubset = waData.loc[waCondition, colsNeeded] #keeps only (1) rows that match the condition I'm looking for and (2) columns I'm interested in

################################################################################################################################################################################################
# 4) Concatenation of gfSubset & waSubset

#Melt gf so it is long rather than wide (need indicator, time, and observation all as columns rather than years as columns) to match with waSubset
gfSubset = gfSubset.loc[:, ~gfSubset.columns.str.contains('^Unnamed')] #from gemini, removing a stray unnamed column before melting
gfMelted = pd.melt(gfSubset, id_vars =["Country Code","Indicator Code"], var_name = "TIME_PERIOD", value_name = "OBS_VALUE") #this will make gf match wa in terms of structure of the dataframe. https://www.geeksforgeeks.org/pandas/reshape-a-pandas-dataframe-using-stackunstack-and-melt-method/ https://pandas.pydata.org/pandas-docs/stable/reference/api/pandas.melt.html

gfMelted['TIME_PERIOD'] = gfMelted['TIME_PERIOD'].astype(int)
waSubset['TIME_PERIOD'] = waSubset['TIME_PERIOD'].astype(int) #so the formats are consistent and we can line things up

#Concatenation of the dataframes; Subset the dataframes to the years of interest (2000-2019) and to only include countries that appear in both dataframes
combined = pd.concat([waSubset, gfMelted], ignore_index=True)
combined = combined[
    combined['TIME_PERIOD'].between(2000, 2019)  #20 year period that both databases contain
    & combined['Country Code'].isin(waSubset['Country Code'].unique()) # waSubset['Country Code'].unique() creates a list of the country codes so we can search through what wa, the df with less countries, has and make sure to only include those countries for gf too in the combined df. 
    & combined['Country Code'].isin(gfMelted['Country Code'].unique())] # even though gf has more countries, it could still be missing countries that wa has, so we do this thinning for safety.

#prevents error with later mean calculations, since observed values all have to be numeric to calculate mean, and we need to have the proper nans in place to avoid errors 
combined['OBS_VALUE'] = pd.to_numeric(combined['OBS_VALUE'], errors='coerce') 

################################################################################################################################################################################################
# 5) Segmentation of the data by income status, then determination of whether countries have high or low foreign liabilities within their peer groups

#First, restructure the data into 20-year (2000-2019) averages for each country, for each indicator
df = (combined.groupby(['Country Code', 'Indicator Code'])['OBS_VALUE'] #group by the country and indicator, then give the observed value
    .mean() #the value returned will be a 20 year average of the observed values for that country & indicator combination
    .unstack('Indicator Code')) #unstack makes it so each indicator is a column, while the country stays as a row

#Add a new column with foreign liabilities as a share of total national wealth, which is designed to be an indicator of reliance on foreign liabilities and can be compared with other countries
df["FL_Share"] = df['WB_CWON_NW_NFL'] / df['WB_CWON_NW_TOW']
df = df.reset_index()

#Attach the income groups from another file (also from World Bank Group)
gfCountry = pd.read_csv("GFDD_Income_Group.csv")[['Country Code', 'IncomeGroup']] #taking only the relavent columns, which are Country Code and IncomeGroup; country code is used in merging the two #This file is the World Bank's World Development Indicators Current classification by income file, downloaded as csv and renamed for clarity. 
df = df.merge(gfCountry, on='Country Code', how='left') #matches up the country codes in df with their respective income groups, adding the income group to the "left" df (df) and using the "right" df (gfCountry) as a key

#Determination of whether a country has high or low foreign liabilities share relative to their income group peers
peerMed = df.groupby('IncomeGroup')['FL_Share'].median() #group by income group, calculate median FL_Share
df['flCat'] = np.nan #build a new column, which will contain either 1 or 0 for each country and represent high or low FL, respectively

for i in range(len(df)):
  group = df.loc[i, 'IncomeGroup'] #determination of which income group a row falls in
  val = df.loc[i, 'FL_Share'] #take the foreign liability share for that row
  med = peerMed.loc[group] #pull the median calculated in peerMed for that row's income group
  if val >= med:
    df.loc[i, 'flCat'] = 1 #high will be equal to or above the median FL share for that income group
  else:
    df.loc[i, 'flCat'] = 0 #low falls below the median FL share for that group

################################################################################################################################################################################################
# 6) T-tests to determine whether there is a statistically significant difference in the 6 GFDD indicators between high FL and low FL countries

highFL = df[df['flCat'] == 1] #this includes countries from all four income groups with high relative FL
lowFL = df[df['flCat'] == 0]

ttests = pd.DataFrame(columns = ['Indicator', 'Label', 'test_stat', 'p-value']) #setting up an empty dataframe

print('')
print("T-Tests for Indicators (High Foreign Liabilities - Low Foreign Liabilities):")
print('')

for indicator in gfIndicators:
  print(gfLabelsDict[indicator]) #label of which indicator the t-test is for
  test = stats.ttest_ind(highFL[indicator].dropna(), lowFL[indicator].dropna(), equal_var=False) #set equal so the result can be reformatted, dropna prevents error, don't assume equal variance 
  t = round(test.statistic, 3) 
  p = round(test.pvalue, 5) 
  print(indicator, ": t =", t, "; p =", p)
  
  newRow = len(ttests) #gives a row number to call in .loc[]s below, starting at zero since there is nothing in the dataframe yet upon the first loop runthrough
  
  ttests.loc[newRow, 'Indicator'] = indicator #build a table to make it easier to read the information for the report
  ttests.loc[newRow, 'Label'] = gfLabelsDict[indicator]
  ttests.loc[newRow, 'test_stat'] = t
  ttests.loc[newRow, 'p-value'] = p
  print('') 

print('')
print('T-Test Table:')
print(ttests)
print('')

alpha_level = 0.05 #alpha level selected for the hypothesis test (null hypothesis is no difference)

print('The following indicators have a statistically significant difference at the', alpha_level, 'level of significance:')

print(ttests.query('`p-value` < @alpha_level')) 

significantOnly = ttests.query('`p-value` < @alpha_level') #saving the table with only statistically significant results

print('')

################################################################################################################################################################################################
# 7) Visual components for the report

#Dictionary (short and long labels) for df

countryCode = ['Country Code']

gfNewLabels = [
  'Bank Depth',
  'Market Depth',
  'Bank Efficiency',
  'Market Efficiency',
  'Bank Stability',
  'Market Stability'
]

gfNewLongLabels = [
  'Bank Depth (Private Credit/GDP)',
  'Market Depth (Stock Market Capitalization)',
  'Bank Efficiency (Net Interest Margin)',
  'Market Efficiency (Turnover Ratio)',
  'Bank Stability (Z-Score)',
  'Market Stability (Price Volatility)'
]

waLabels = [
  'National Comprehensive Wealth',
  'Foreign Liabilities'
]

waLongLabels =[
  'National Comprehensive Wealth Per Capita (Current USD)',
  'Foreign Liabilities Per Capita (Current USD)'
]

newLabels = ['Foreign Lending Share of Total Wealth', 'Income Group', 'FL Category']
newLongLabels = ['Foreign Lending Share of Total Wealth Per Capita (FL/NCW) Current USD', 'Income Group', 'Foreign Lending Category']

dfLabels = countryCode + gfNewLabels + waLabels + newLabels #putting all the necessary labels together for df

dfLongLabels = countryCode + gfNewLongLabels + waLongLabels +newLongLabels

dfLabelsDict = dict(zip(df.columns.unique(), dfLabels))
dfLongLabelsDict = dict(zip(df.columns, dfLongLabels))

#Set up for all 4 plots

rc_params = {'text.color': '#0E315F',
    'axes.labelcolor': '#0E315F',
    'xtick.color': '#0E315F',
    'ytick.color': '#0E315F',
    'axes.spines.right':False,
    'axes.spines.top':False,
    'legend.frameon':True,
    'legend.framealpha': 0.8,
    'figure.constrained_layout.use':True,
    'figure.constrained_layout.w_pad': 0.08,
    'figure.constrained_layout.h_pad': 0.08,
    'figure.constrained_layout.wspace': 0.05,
    'savefig.bbox': 'tight'} #four lines below figure.constrained_layout.use' are from gemini to fix spacing/legibility issues
  #rc parameters source: https://matplotlib.org/stable/users/explain/configuration.html

sns.set_theme(palette = ['#0E315F','#E69F0A','#C1C4C6', '#5B84B1'],
  font='Tahoma',
  rc= rc_params) 

incOrder = ['Low income', 'Lower middle income', 'Upper middle income', 'High income'] #used so the graphs split by income groups present them in a logical order
df['flCat'] = df['flCat'].map({0:'Low FL', 1:'High FL'}) #map replaces 0 and 1 with the labels for the legend

#Faceted histogram of the GFDD indicators for the 4 income groups to demonstrate why they need to be compared within income groups (vs doing just a raw high vs low FL)
for indicator in gfIndicators:
  g = sns.displot(
    data=df,
    x=indicator,
    col='IncomeGroup',
    col_order=incOrder,
    kind='hist',
    stat='percent',
    common_norm=False
  ) #displot allows a faceted histogram; percent used to show proportion rather than raw count since sample sizes are different; common_norm=False makes it so each figure adds to 100 (rather than all 4 faceted histograms adding to 100 combined)
  g.fig.suptitle(gfLabelsDict[indicator]) 
  g.set_titles("{col_name}") #sets the individual facet panel titles
  g.set_axis_labels(gfLongLabelsDict[indicator], 'Percent') #x axis, y axis
  plt.ylim(0,100) #so that all of the displots have the same range and thus can be visually compared easier
  g.tight_layout(pad = 1.5)
  plt.show()

#Another faceted histogram with hue of flCat
for indicator in gfIndicators:
  g = sns.displot(
    data=df,
    x=indicator,
    hue='flCat',
    col='IncomeGroup',
    col_order=incOrder,
    kind='hist',
    multiple='layer',
    stat='percent',
    common_norm=False
  )
  g.fig.suptitle(gfLabelsDict[indicator] + ' for High v Low FL') 
  g.set_axis_labels(gfLongLabelsDict[indicator], 'Percent')
  g.set_titles("{col_name}") 
  plt.ylim(0,100)
  g._legend.set_title('FL Reliance Group')
  g.tight_layout(pad = 1.5)
  plt.show()

#Boxplots of the six indicators from gf, with a separate boxplot for each income group
for indicator in gfIndicators:
  title = dfLabelsDict[indicator] + ' vs Foreign Liability Reliance Group'
  plt.figure()
  sns.boxplot(
    data = df,
    x= 'flCat',
    y= indicator,
    hue= 'IncomeGroup',
    hue_order= incOrder
  )
  plt.title(title)
  plt.xlabel('Foreign Liability Group')
  plt.ylabel(dfLongLabelsDict[indicator])
  plt.legend(title='Income Group') #different from above since boxplot works differently than displot for legend; using hue rather than col here
  plt.show()

#Scatterplot with trendline to view relationship between the bank and market indicators for each factor (Efficiency, Stability, Depth)

bankIndicators = ['GFDD.EI.01', 'GFDD.SI.01', 'GFDD.DI.01']
marketIndicators = ['GFDD.EM.01', 'GFDD.SM.01', 'GFDD.DM.01']

for x, y in zip(bankIndicators, marketIndicators):
  g = sns.lmplot(data=df, 
            x=x, 
            y=y,
            col="IncomeGroup",
            col_order=incOrder) 
  g.fig.suptitle(gfLabelsDict[x] + ' vs ' + gfLabelsDict[y]) 
  g.set_axis_labels(gfLongLabelsDict[x], gfLongLabelsDict[y]) 
  g.set_titles("{col_name}")
  g.tight_layout(pad = 1.5)
  plt.show()
