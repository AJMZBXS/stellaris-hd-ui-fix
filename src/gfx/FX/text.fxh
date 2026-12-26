VertexStruct VS_DEFAULT_TEXT_INPUT
{
	float4	vPosition	: POSITION;
	float2	vTexCoord	: TEXCOORD0;
	float4	vColor		: COLOR;
};

VertexStruct VS_DEFAULT_TEXT_OUTPUT
{
	float4	vPosition	: PDX_POSITION;
	float2	vTexCoord	: TEXCOORD0;
	float4	vColor		: TEXCOORD1;
	float4	vHdGrid		: TEXCOORD2;		// HD UI Text: position on the screen (-1..1), screen halves per layout unit
};


ConstantBuffer( TextVertex, 1, 1 )		# Default vertex constants
{
	float4x4	_TextMatrix_;
	float4		_TextModColor_;
};

ConstantBuffer( TextPixel, 0, 0 )		# Default pixel constants
{
	float4		_TextColorAdd_;
};


Code
	ConstantBuffers = { TextVertex }
[[
	VS_DEFAULT_TEXT_OUTPUT DefaultTextVertexShader( VS_DEFAULT_TEXT_INPUT v )
	{
		VS_DEFAULT_TEXT_OUTPUT Out;

		Out.vPosition  	= mul( _TextMatrix_, v.vPosition );
		Out.vTexCoord  	= v.vTexCoord;
		Out.vColor		= v.vColor * _TextModColor_;
		Out.vHdGrid		= float4( Out.vPosition.xy, _TextMatrix_[0][0], _TextMatrix_[1][1] );

		return Out;
	}
]]


Code
	ConstantBuffers = { TextPixel }
[[
#ifdef PDX_DIRECTX_11
	// HD UI Text: a page made by tools/hdfont.py is not a picture but a memory of 32-bit words, described in that file.
	// For every glyph it holds finished pictures for the scales 1.0, 1.1 ... 2.0, one pixel for one pixel of the screen,
	// and one of three times the size, which is averaged for any other scale. The texture coordinates only carry the number
	// of the glyph and the place inside its rectangle.
	// The GUI's virtual size is a whole number, so 1.8 on a 2160 line screen is really 2160 / 1199 = 1.8015.
	// vReal = that true scale in pixels per unit (0 = unknown), vPos = centre of this pixel on the screen.
	static const int HD_FONT_MAGIC = 72 + 68 * 256 + 84 * 65536;		// "HDT", followed by "2"
	static const int HD_FONT_FIRST = 8;
	static const int HD_FONT_ENTRY = 25;
	static const int HD_FONT_BASE = 11;									// number of the picture of three times the size

	// a page is 4096 words wide; in the smaller textures of other fonts most of these places do not exist and read as 0
	int4 HdFontWord( in sampler2D _Font_, int n )
	{
		return int4( _Font_._Texture.Load( int3( n & 4095, n >> 12, 0 ) ).bgra * 255.0 + 0.5 );
	}

	uint HdFontBits( in sampler2D _Font_, int n )
	{
		uint4 w = uint4( HdFontWord( _Font_, n ) );
		return w.x | w.y << 8 | w.z << 16 | w.w << 24;
	}

	// One pixel of a picture. Kind 0: coverage; 1: coverage of the glyph and the dark glow around it; 2: finished colour, premultiplied
	float4 HdFontPixel( in sampler2D _Font_, int nKind, int nFirst, int2 vSize, int2 p )
	{
		float4 c = float4( 0, 0, 0, 0 );
		if ( p.x >= 0 && p.y >= 0 && p.x < vSize.x && p.y < vSize.y )
		{
			int i = p.y * vSize.x + p.x;
			int n = i & 7;
			int4 w = HdFontWord( _Font_, nFirst + ( nKind == 0 ? i >> 3 : nKind == 1 ? i >> 1 : i ) );
			if ( nKind == 0 )
			{
				int b = n < 4 ? ( n < 2 ? w.x : w.y ) : ( n < 6 ? w.z : w.w );
				c.x = float( ( n & 1 ) == 0 ? b & 15 : b >> 4 ) / 15.0;
			}
			else if ( nKind == 1 )
				c.xy = float2( ( n & 1 ) == 0 ? w.xy : w.zw ) / 255.0;
			else
				c = float4( float3( w.zyx ) * ( float( w.w ) / 65025.0 ), float( w.w ) / 255.0 );
		}
		return c;
	}

	float4 HdFontColour( float4 c, int nKind, float vLight )
	{
		if ( nKind == 0 )
			return float4( 1, 1, 1, c.x );
		if ( nKind == 2 )
			return float4( c.rgb / max( c.a, 0.0001 ), c.a );
		float vAlpha = 1.0 - ( 1.0 - c.x ) * ( 1.0 - c.y );
		return float4( ( vLight * c.x / max( vAlpha, 0.0001 ) ).xxx, vAlpha );
	}

	// vDx, vDy: change of vUV to the next pixel. False if the texture is no page of ours
	bool HdFontSample( in sampler2D _Font_, float2 vUV, float2 vDx, float2 vDy, float2 vPos, float2 vReal, out float4 vResult )
	{
		vResult = float4( 0, 0, 0, 0 );
		int4 vMagic = HdFontWord( _Font_, 0 );
		int4 vHead = HdFontWord( _Font_, 1 );		// kind, brightness of the glyphs, units per cell
		int4 vGrid = HdFontWord( _Font_, 2 );		// columns, rows
		[branch] if ( vMagic.x + vMagic.y * 256 + vMagic.z * 65536 != HD_FONT_MAGIC || vMagic.w != 50 )
			return false;

		int nKind = vHead.x;
		float vLight = float( vHead.y ) / 255.0;
		float vPitch = float( vHead.z );
		float2 vPage = float2( vGrid.xy ) * vPitch;			// size of the page in layout units
		int2 vCell = int2( floor( vUV * float2( vGrid.xy ) + 0.004 ) );		// a pixel exactly on the left edge must not slip into the cell before
		int nEntry = HD_FONT_FIRST + HD_FONT_ENTRY * ( vCell.y * vGrid.x + vCell.x );
		vDx *= vPage;										// units per pixel
		vDy *= vPage;
		float2 vRate = max( float2( length( vDx ), length( vDy ) ), 0.00001 );
		float vStep = round( ( vReal.x + vReal.y ) * 5.0 ) * 0.1;
		float2 vOff = abs( vReal - vStep ) / 0.0025 + abs( vReal * vRate - 1.0 ) * ( vStep / 0.01 );
		int nStep = int( vStep * 10.0 + 0.5 );
		bool bStraight = abs( vDx.y ) + abs( vDy.x ) < 0.002 * vRate.x;
		bool bExact = bStraight && max( vOff.x, vOff.y ) < vStep && ( nStep == 30 || ( nStep >= 10 && nStep <= 20 ) );
		int nPicture = bExact && nStep < 30 ? nStep - 10 : HD_FONT_BASE;
		int4 vRect = HdFontWord( _Font_, nEntry );
		int4 vA = HdFontWord( _Font_, nEntry + 1 + 2 * nPicture );
		int4 vB = HdFontWord( _Font_, nEntry + 2 + 2 * nPicture );
		[branch] if ( bExact && vB.w == 0 )							// rare glyphs have the large picture only
		{
			bExact = false;
			vA = HdFontWord( _Font_, nEntry + 1 + 2 * HD_FONT_BASE );
			vB = HdFontWord( _Font_, nEntry + 2 + 2 * HD_FONT_BASE );
		}
		float2 vPen = vUV * vPage - float2( vCell ) * vPitch + float2( vRect.x - 128, 128 - vRect.y );		// units from the pen, down from the baseline
		int nFirst = vA.x + vA.y * 256 + vA.z * 65536;
		int2 vSize = int2( vA.w, vB.x );
		int2 vFrom = int2( vB.y - 128, 128 - vB.z );		// first column and row, counted from the pen and the baseline

		[branch] if ( bExact )
		{
			// The place of pen and baseline on the screen is rounded once, then pixels are counted from there: no row or column of
			// a glyph can appear twice or get lost, and all glyphs of a line stand on the same row.
			float2 vPlace = round( ( vPos / vReal - vPen ) * 64.0 ) / 64.0;		// layout units on the screen
			int2 p = int2( floor( vPos - vPlace * vReal - 0.02 ) );
			vResult = HdFontColour( HdFontPixel( _Font_, nKind, nFirst, vSize, p - vFrom ), nKind, vLight );
			return true;
		}

		// Any other scale: average the large picture over the pixel's footprint. The horizontal weights soften stems and
		// the alpha curve lifts edges exactly as tools/hdfont.py does for the finished pictures (native text look).
		// Text smaller than 1x (names on the galaxy map from far away) would get too bold that way: plain average there.
		static const float vWeight[3] = { 0.3188, 0.1531, 0.0281 };
		float vSmall = saturate( max( vRate.x, vRate.y ) * 2.5 - 2.5 );		// 0 from 1x up, 1 from 0.7x down
		float2 vTexel = vPen * 3.0 - float2( vFrom ) - 0.5;
		float4 vSum = float4( 0, 0, 0, 0 );
		// The taps lie on a straight grid, so most texels would be read many times: add up the weights per column and per row first.
		// A text that is turned (names of empires on the galaxy map) has them for each texel, and only a tiny one needs the taps one by one.
		float vWide = vDx.x * 3.0 * ( 1.0 - 0.34 * vSmall );
		float2 vReach = float2( abs( vWide ), abs( vDy.y ) * 1.125 ) + 1.0;
		int2 vLo = max( int2( ceil( vTexel - vReach ) ), int2( 0, 0 ) );
		int2 vHi = min( int2( floor( vTexel + vReach ) ), vSize - 1 );
		[branch] if ( bStraight && max( vRate.x, vRate.y ) < 3.5 )		// up to there a row has 16 columns at most; even smaller, the taps one by one are cheaper
		{
			float vAcross[16];
			[loop] for ( int k = 0; k <= vHi.x - vLo.x; ++k )
			{
				float x = float( vLo.x + k ) - vTexel.x;
				float3 t = saturate( 1.0 - abs( x - vWide * float3( 0.2, 0.6, 1.0 ) ) ) + saturate( 1.0 - abs( x + vWide * float3( 0.2, 0.6, 1.0 ) ) );
				vAcross[k] = dot( t, float3( vWeight[0], vWeight[1], vWeight[2] ) );
			}
			[loop] for ( int y = vLo.y; y <= vHi.y; ++y )
			{
				float vDown = dot( saturate( 1.0 - abs( float( y ) - vTexel.y - vDy.y * float4( -1.125, -0.375, 0.375, 1.125 ) ) ), float4( 0.25, 0.25, 0.25, 0.25 ) );
				int n = y * vSize.x + vLo.x;
				[branch] if ( nKind == 0 )		// eight texels in a word
				{
					uint3 w = uint3( HdFontBits( _Font_, nFirst + ( n >> 3 ) ), HdFontBits( _Font_, nFirst + ( n >> 3 ) + 1 ), n - vLo.x + vHi.x >> 3 > ( n >> 3 ) + 1 ? HdFontBits( _Font_, nFirst + ( n >> 3 ) + 2 ) : 0 );
					int m = n & 7;
					float vLine = 0;
					[loop] for ( int j = 0; j <= vHi.x - vLo.x; ++j )
					{
						int q = m + j;
						uint u = q < 8 ? w.x : q < 16 ? w.y : w.z;
						vLine += float( u >> ( ( q & 7 ) * 4 ) & 15 ) * vAcross[j];
					}
					vSum.x += vLine * vDown / 15.0;
				}
				else
				{
					[loop] for ( int x = vLo.x; x <= vHi.x; ++x )
						vSum += HdFontPixel( _Font_, nKind, nFirst, vSize, int2( x, y ) ) * ( vAcross[x - vLo.x] * vDown );
				}
			}
		}
		else
		{
			[branch] if ( max( vRate.x, vRate.y ) < 1.001 )
			{
				// Turned: the same weights, but along the two directions of the pixel. a, b: these directions, d: from the pixel to the texel
				float2 a = vDx / vRate.x;
				float2 b = vDy / vRate.y;
				float vCross = 1.0 / max( abs( a.x * b.y - a.y * b.x ), 0.01 );
				float3 m = vRate.x * float3( 0.6, 1.8, 3.0 );
				float2 n = vRate.y * float2( 0.375, 1.125 );
				float2 vEnd = float2( m.z + 1.0, n.y + 1.0 );
				vReach = abs( a ) * vEnd.x + abs( b ) * vEnd.y;
				vEnd /= vCross;
				float vAll = 0;
				[loop] for ( int y = int( ceil( vTexel.y - vReach.y ) ); y <= int( floor( vTexel.y + vReach.y ) ); ++y )
				{
					// the part of this row that has any weight
					float2 d = float2( 0, float( y ) - vTexel.y );
					float2 g = ( d.y * b.x + vEnd.x * float2( -1, 1 ) ) / ( abs( b.y ) < 0.0001 ? 0.0001 : b.y );
					float2 h = ( d.y * a.x + vEnd.y * float2( -1, 1 ) ) / ( abs( a.y ) < 0.0001 ? 0.0001 : a.y );
					int nFrom = int( ceil( vTexel.x + max( max( min( g.x, g.y ), min( h.x, h.y ) ), -vReach.x ) ) );
					int nTo = int( floor( vTexel.x + min( min( max( g.x, g.y ), max( h.x, h.y ) ), vReach.x ) ) );
					[loop] for ( int x = nFrom; x <= nTo; ++x )
					{
						d.x = float( x ) - vTexel.x;
						float u = abs( d.x * b.y - d.y * b.x ) * vCross;
						float v = abs( d.y * a.x - d.x * a.y ) * vCross;
						float w = dot( saturate( 1.0 - abs( u - m ) ) + saturate( 1.0 - u - m ), float3( vWeight[0], vWeight[1], vWeight[2] ) )
							* dot( saturate( 1.0 - abs( v - n ) ) + saturate( 1.0 - v - n ), float2( 0.25, 0.25 ) );
						vAll += w;
						vSum += HdFontPixel( _Font_, nKind, nFirst, vSize, int2( x, y ) ) * w;
					}
				}
				vSum /= max( vAll, 0.0001 );
			}
			else
			{
				// tiny
				[loop] for ( int i = 0; i < 6; ++i )
				{
					[loop] for ( int j = 0; j < 4; ++j )
					{
						float2 q = vTexel + vDx * ( ( i * 1.2 - 3.0 ) * ( 1.0 - 0.34 * vSmall ) ) + vDy * ( j * 0.75 - 1.125 );
						int2 n = int2( floor( q ) );
						float2 f = q - float2( n );
						float4 vTap = HdFontPixel( _Font_, nKind, nFirst, vSize, n ) * ( ( 1.0 - f.x ) * ( 1.0 - f.y ) )
							+ HdFontPixel( _Font_, nKind, nFirst, vSize, n + int2( 1, 0 ) ) * ( f.x * ( 1.0 - f.y ) )
							+ HdFontPixel( _Font_, nKind, nFirst, vSize, n + int2( 0, 1 ) ) * ( ( 1.0 - f.x ) * f.y )
							+ HdFontPixel( _Font_, nKind, nFirst, vSize, n + int2( 1, 1 ) ) * ( f.x * f.y );
						vSum += vTap * ( vWeight[ i < 3 ? 2 - i : i - 3 ] * 0.25 );
					}
				}
			}
		}
		if ( nKind < 2 )
			vSum.x += vSum.x * ( 1.0 - vSum.x ) * ( 1.1410 - 0.7442 * vSum.x ) * ( 1.0 - vSmall );
		vResult = HdFontColour( vSum, nKind, vLight );
		return true;
	}
#endif

	//@ hd_sprite.fxh	(tools/hdshader.py puts the core of that file here)

	float4 HdFontTextureSample( in sampler2D _FontTexture_, float2 vTexCoord, float2 vPos, float2 vReal )
	{
	#ifdef PDX_DIRECTX_11
		// Whatever has no page of ours is treated like the sprites: the small pictures inside a text, such as those of the resources,
		// which are drawn by this shader as well, and the glyphs of all other fonts.
		float4 OutColor;
		float2 vDx = ddx( vTexCoord );
		float2 vDy = ddy( vTexCoord );
		bool bHd = HdFontSample( _FontTexture_, vTexCoord, vDx, vDy, vPos, vReal, OutColor );
		[branch] if ( !bHd )
			OutColor = HdDraw( _FontTexture_, _FontTexture_._Texture.SampleGrad( _FontTexture_._Sampler, vTexCoord, vDx, vDy ), vTexCoord, float2( 0, 0 ), vDx, vDy, float2( 0, 0 ), true );
	#else
	    float4 OutColor = tex2D( _FontTexture_, vTexCoord );
	#endif
		OutColor.rgb += _TextColorAdd_.rgb;
		return OutColor;
	}

	float4 DefaultFontTextureSample( in sampler2D _FontTexture_, float2	vTexCoord )
	{
		return HdFontTextureSample( _FontTexture_, vTexCoord, float2( 0, 0 ), float2( 0, 0 ) );
	}

	float4 DefaultTextPixelShader( VS_DEFAULT_TEXT_OUTPUT v, in sampler2D _FontTexture_ )
	{
		float2 vPos = float2( 0, 0 );
		float2 vReal = float2( 0, 0 );
	#ifdef PDX_DIRECTX_11
		// size of the screen (or render target) in pixels, exact: this pixel's number against its place in -1..1
		vPos = v.vPosition.xy;
		vReal = abs( v.vHdGrid.zw ) * round( vPos * 2.0 / float2( 1.0 + v.vHdGrid.x, 1.0 - v.vHdGrid.y ) ) * 0.5;
	#endif
	    float4 OutColor = HdFontTextureSample( _FontTexture_, v.vTexCoord, vPos, vReal );
		OutColor *= v.vColor;
	    return OutColor;
	}
]]
